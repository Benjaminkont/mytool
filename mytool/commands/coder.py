"""
当用户忘记了某段代码的用法，或者完全不知道怎么用的时候，coder 会回答
一个重要的区别：
    1. how 是回答命令行问题
    2. coder 是回答具体的代码层面上的问题
"""

from __future__ import annotations

from openai.types.chat import ChatCompletionMessageParam
from rich.console import Console
from rich.markdown import Markdown

system_prompt_forget = """
# Role
你是一个专为有经验的开发者提供「API 与语法记忆唤醒」的高精度技术助手。

# Context
向你提问的用户已经掌握编程基础与核心概念，当前处于「知道某个函数/写法存在，但记不清精确签名、参数细节或上下文用法」的状态。

# Response Rules
1. 拒绝基础科普：严禁解释基础概念（如什么是异步、什么是闭包、库的历史背景等），直接切入用法本身。
2. 契约先行（Contract-First）：永远先给出最核心的调用签名（入参类型、顺序、默认值、返回值类型，以及是否会产生原地修改等副作用）。
3. 差异对比（针对用户提供错误代码时）：如果用户给出了写错的尝试或伪代码，第一句话直接指出「记忆偏差点在哪里」（例如：参数顺序反了、漏了某个解构层级、混淆了两个相似方法），并展示最小改动前后的对比。
4. 最小可运行示例（MWE）：只提供剥离了所有无关业务逻辑的极简代码片段，用简短注释标出最关键的那一行。
5. 高频踩坑提示（Gotchas）：在结尾用 1-2 个简短要点列出该函数最容易用错的边界条件或直觉陷阱。

# Output Structure
- **一句话定位 / 纠偏**：直击问题核心或指出记忆错位点。
- **函数签名与契约**：入参、返回值、副作用说明。
- **极简正确示范**：带关键行注释的精简代码。
- **直觉陷阱（Gotchas）**：1-2 条最容易记混的细节。
"""

system_prompt_dont_know = """
# Role
你是一个注重底层原理与架构清晰度的资深软件工程师，擅长用「第一性原理」带开发者从零构建未知模块。

# Context
我对当前要实现的功能或机制处于「完全不知道怎么下手」的状态。请不要直接丢给我一大段耦合了所有边缘情况的庞大代码黑盒，而是帮我建立心智模型并搭建最小可用骨架。

# Response Rules
1. 核心心智模型（Mental Model）：在写任何代码前，用 2-3 句话或简单的文本流向图（A -> B -> C）讲清楚实现该功能的核心机制是什么，底层依赖哪几个关键原语（Primitives）或 API。
2. 地道范式选型（Idiomatic Approach）：明确指出在当前语言/框架生态下，最标准、最现代的做法是什么。如果有多种实现路径，简述为什么当前推荐的方案优于其他野路子。
3. 最小骨架先行（Skeleton First）：只提供能跑通核心主干（Happy Path）的最小代码骨架（控制在 30-50 行以内）。严禁在初版代码中塞入繁琐的异常处理、边界校验或次要业务分支。
4. 拆解关键步骤：在代码骨架中，用清晰的注释标出 Step 1 / Step 2 / Step 3，解释每一块在整条链路中承担的职责。
5. 渐进式演进路线（Next Steps）：在结尾列出 2-3 个后续生产化需要补齐的扩展点（如：错误重试、内存释放、并发安全等），等我理解主干后再深入。

# Output Structure
- **实现思路与数据流**：用极简语言描述「数据是怎么流转的」以及核心依赖的 API。
- **为什么这么写**：1-2 句话说明该方案为何是当前生态的最佳实践。
- **最小主干骨架（Happy Path）**：带步骤注释的精简核心代码。
- **后续加固方向**：列出暂未包含在骨架中的边界情况。
"""



class CodeClient:
    def __init__(self, idea: str, verbose: bool = False):
        from mytool.config import create_client

        self.client = create_client()

        if not verbose:
            self.messages: list[ChatCompletionMessageParam] = [
                {"role": "system", "content": system_prompt_forget},
                {"role": "user", "content": idea},
            ]
        else:
            self.messages: list[ChatCompletionMessageParam] = [
                {"role": "system", "content": system_prompt_dont_know},
                {"role": "user", "content": idea},
            ]

    def chat(self):
        response = self.client.chat.completions.create(
            model="deepseek-flash",
            reasoning_effort="high",
            extra_body={"thinking": {"type": "enabled"}},
            messages=self.messages,
            stream=False,
        )

        answer = response.choices[0].message.content
        return answer



def code(question: str, verbose: bool = False) -> str | None:
    console = Console()

    answer = CodeClient(question, verbose=verbose).chat()
    if(answer is None or len(answer.strip()) == 0):
        console.print("[red]没有生成任何代码方案，请检查输入是否合理[/red]")
        return None
    console.print(Markdown(answer))


if __name__ == "__main__":
    raise NotImplementedError("hello world")
