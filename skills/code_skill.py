"""Write code from one request and save it to Documents. The code is saved, never run."""
import re

from ai.llm import LLMError, build_client
from skills.base import Param, Tool, ToolResult, register_skill

SYSTEM = "You are a careful programmer. Reply with one complete, working file and nothing else: no explanation."


@register_skill
def setup(ctx):
    def writecode(filename: str, task: str) -> ToolResult:
        path = f"documents/{filename}"
        if ctx.files.resolve(path).exists():          # check first, so no model call is wasted
            return ToolResult(False, f"{filename} already exists. Choose another name.")
        messages = [{"role": "system", "content": SYSTEM},
                    {"role": "user", "content": f"File name: {filename}\nTask: {task}"}]
        try:
            reply = build_client(ctx.cfg).chat(messages, None, max_tokens=4000)
        except LLMError as exc:
            return ToolResult(False, str(exc))
        code = (reply.get("content") or "").strip()
        code = re.sub(r"\A```[^\n]*\n|\n```\Z", "", code)
        if not code:
            return ToolResult(False, "The model sent no code.")
        ctx.files.newfile(path, code + "\n")
        return ToolResult(True, f"Saved the code to {path}. It has not been run or tested.")

    return [Tool("writecode", "Write a program or script from a description and save it as a new file in Documents, "
                 "e.g. filename 'timer.py'. Does not run it.", "safe",
                 [Param("filename"), Param("task", rest=True)], writecode, say_errors=True)]
