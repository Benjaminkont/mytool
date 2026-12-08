import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

from mytool.cli import build_parser
from mytool.commands.config import config
from mytool.commands.trans import translate
from mytool.config import config_path, model_options, settings


class ConfigTests(unittest.TestCase):
    def setUp(self):
        """用临时主目录和隔离的环境变量运行测试，避免读写用户的真实配置。"""
        home = self.enter_temp_home()
        env = patch.dict(os.environ, {'HOME': home}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        out = redirect_stdout(io.StringIO())
        self.output = out.__enter__()
        self.addCleanup(out.__exit__, None, None, None)

    def enter_temp_home(self):
        """创建一个临时目录作为 HOME，并登记测试结束时的清理动作。"""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        return directory.name

    def test_positionals_and_model_options(self):
        """验证位置参数能分发到设置函数，并检查保存的值如何影响请求参数。"""
        parser, _ = build_parser()
        args = parser.parse_args(['config', 'model', 'example'])
        args.func(args.item, args.value)
        self.assertEqual(model_options(), {'model': 'example'})
        config('effect', 'low')
        self.assertEqual(model_options(manual=True)['reasoning_effort'], 'low')

    def test_key_is_private_and_not_reused_on_endpoint_change(self):
        """检查配置文件权限、输出是否隐藏密钥，以及换地址后旧密钥是否被清掉。"""
        with patch('mytool.commands.config.getpass.getpass', return_value='private'), patch('builtins.open', wraps=open) as op:
            # 只模拟终端输入；配置仍然写入临时目录里的真实文件。
            op.side_effect = lambda path, *a, **kw: io.StringIO() if path == '/dev/tty' else real_open(path, *a, **kw)
            config('api', None)
        config(None, None)
        self.assertNotIn('private', self.output.getvalue())
        self.assertEqual(config_path().stat().st_mode & 0o777, 0o600)
        config('base', 'https://example.test/v1')
        self.assertEqual(settings()['DEEPSEEK_API_KEY'], '')

    def test_catalog(self):
        """模拟模型列表接口，分别检查 ls 的摘要与 show 的详情，无需联网。"""
        model = Mock(id='example')
        model.model_dump.return_value = {'id': 'example', 'effort': {'supported_levels': ['high']}}
        with patch('mytool.commands.config.create_client') as client:
            client.return_value.models.list.return_value = [model]
            config('model', 'ls')
            config('show', 'example')
        self.assertIn('high', self.output.getvalue())
        self.assertIn('"id": "example"', self.output.getvalue())

    def test_show_reports_settings_without_contacting_model_service(self):
        parser, _ = build_parser()
        args = parser.parse_args(['config', 'show'])
        with patch.dict(os.environ, {
            'BASE_URL': 'https://example.test/v1',
            'DEEPSEEK_API_KEY': 'private',
            'MYTOOL_MODEL': 'example',
            'MYTOOL_EFFORT': 'low',
            'MYTOOL_CACHE': 'remote',
        }), patch('mytool.commands.config.create_client') as client:
            args.func(args.item, args.value)
        client.assert_not_called()
        self.assertEqual(self.output.getvalue().splitlines(), [
            'base: https://example.test/v1',
            'api: 已配置',
            'model: example',
            'effort: low',
            'cache (trans): remote',
        ])
        self.assertFalse(config_path().exists())

    def test_cache_default_and_legacy(self):
        """查看不会创建配置；旧的 postgres 设置仍然显示为 remote。"""
        config('cache', None)
        self.assertIn('cache (trans): local', self.output.getvalue())
        self.assertFalse(config_path().exists())
        with patch.dict(os.environ, {'MYTOOL_CACHE': 'postgres'}):
            config(None, None)
        self.assertIn('cache (trans): remote', self.output.getvalue())

    def test_cache_selection(self):
        """模拟远端缓存命中，并确认非法选项不会覆盖已保存的选择。"""
        config('cache', 'remote')
        with patch('mytool.share_cache.lookup', return_value='译文') as lookup:
            self.assertEqual(translate(None, 'sample'), '译文')
            lookup.assert_called_once()
        with self.assertRaises(RuntimeError):
            config('cache', 'wrong')
        self.assertEqual(settings()['MYTOOL_CACHE'], 'remote')


real_open = open
