import os
import shlex
import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import psycopg

from mytool import share_cache
from mytool.cache_tunnel import CacheTunnel
from mytool.commands import remote_init
from mytool.config import config_path, ensure_env_file, settings


class RemoteInitializationTests(unittest.TestCase):
    def setUp(self):
        contexts = ExitStack()
        self.addCleanup(contexts.close)
        home = contexts.enter_context(TemporaryDirectory())
        contexts.enter_context(patch.object(Path, "home", return_value=Path(home)))
        contexts.enter_context(patch.dict(os.environ, clear=True))
        contexts.enter_context(patch("builtins.print"))
        ensure_env_file()

    def test_create_account_then_save_working_profile(self):
        with (
            patch("builtins.input", side_effect=["gongwang", "", "", "", "", "", "", "y"]),
            patch.object(remote_init, "_ssh_defaults", return_value={"user": "ubuntu", "port": "2222"}),
            patch.object(remote_init.socket, "gethostname", return_value="Jige.Box"),
            patch.object(CacheTunnel, "ensure_open") as open_tunnel,
            patch.object(remote_init.subprocess, "run") as provision,
            patch.object(remote_init.getpass, "getpass", return_value="fixture-password"),
            patch.object(remote_init.psycopg, "connect") as connect,
        ):
            connect.return_value.__enter__.return_value.execute.return_value.fetchone.return_value = (True,)
            remote_init.configure_remote_cache()

        open_tunnel.assert_called_once_with(interactive=True)
        arguments = provision.call_args.args[0]
        psql = shlex.split(arguments[-1])
        self.assertIn("-t", arguments)
        self.assertIn("--single-transaction", psql)
        self.assertIn('CREATE ROLE "mytool_jige" LOGIN', psql)
        self.assertIn("\\password mytool_jige", psql)
        self.assertNotIn("fixture-password", arguments[-1])
        connect.assert_called_once_with(
            connect_timeout=5, host="127.0.0.1", hostaddr="127.0.0.1", port=15432,
            dbname="mytooldb", user="mytool_jige", password="fixture-password",
        )
        self.assertEqual(settings()["MYTOOL_CACHE"], "remote")
        self.assertEqual(settings()["MYTOOL_CACHE_SSH_PORT"], "2222")
        self.assertEqual(config_path().stat().st_mode & 0o777, 0o600)

    def test_wrong_password_with_existing_user_does_not_change_configuration(self):
        original = config_path().read_bytes()
        with (
            patch("builtins.input", side_effect=["gongwang", "", "", "", "", "", "existing_user", "n"]),
            patch.object(remote_init, "_ssh_defaults", return_value={"user": "ubuntu", "port": "2222"}),
            patch.object(CacheTunnel, "ensure_open"),
            patch.object(remote_init, "_create_database_user") as provision,
            patch.object(remote_init.getpass, "getpass", return_value="wrong"),
            patch.object(remote_init.psycopg, "connect", side_effect=psycopg.OperationalError("bad password")),
            self.assertRaisesRegex(RuntimeError, "PostgreSQL 验证失败"),
        ):
            remote_init.configure_remote_cache()
        provision.assert_not_called()
        self.assertEqual(config_path().read_bytes(), original)

    def test_cache_reads_saved_tunnel_settings_and_keeps_manual_connections(self):
        with patch.object(share_cache.psycopg, "connect") as connect:
            share_cache._connect()
            connect.assert_called_once_with(connect_timeout=5)

        values = {
            "MYTOOL_CACHE_SSH_HOST": "gongwang",
            "MYTOOL_CACHE_SSH_USER": "ubuntu",
            "MYTOOL_CACHE_SSH_PORT": "2222",
            "MYTOOL_CACHE_LOCAL_PORT": "15432",
            "MYTOOL_CACHE_DB_PORT": "5432",
            "MYTOOL_CACHE_DB_NAME": "mytooldb",
            "MYTOOL_CACHE_DB_USER": "mytool_jige",
            "MYTOOL_CACHE_DB_PASSWORD": "fixture-password",
        }
        with (
            patch.object(share_cache, "settings", return_value=values),
            patch.object(CacheTunnel, "ensure_open") as open_tunnel,
            patch.object(share_cache.psycopg, "connect") as connect,
        ):
            share_cache._connect()
        open_tunnel.assert_called_once()
        connect.assert_called_once_with(
            connect_timeout=5, host="127.0.0.1", hostaddr="127.0.0.1", port=15432,
            dbname="mytooldb", user="mytool_jige", password="fixture-password",
        )
