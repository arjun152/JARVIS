"""Files and folders, fenced inside the user's home (rules live in automation/files.py).
Moves and renames record how to reverse themselves, so 'undo that' works."""
from skills.base import Param, Tool, ToolResult, register_skill
from automation import files


@register_skill
def setup(ctx):
    space = ctx.files

    def wrap(fn):
        return lambda **kw: ToolResult(True, fn(**kw))

    def t_renamefile(path: str, newname: str) -> ToolResult:
        src = space.resolve(path)
        new_path = src.with_name(files.check_name(newname))
        message = space.renamefile(path, newname)
        undo = {"tool": "renamefile", "args": {"path": str(new_path), "newname": src.name},
                "label": f"renamed '{new_path.name}' back to '{src.name}'"}
        return ToolResult(True, message, undo)

    def t_movefile(source: str, dest: str) -> ToolResult:
        src = space.resolve(source)
        dest_path = space.resolve(dest)
        final = dest_path / src.name if dest_path.is_dir() else dest_path
        message = space.movefile(source, dest)
        undo = {"tool": "movefile", "args": {"source": str(final), "dest": str(src)},
                "label": f"moved '{src.name}' back to {src.parent}"}
        return ToolResult(True, message, undo)

    path_rest = Param("path", rest=True)
    return [
        Tool("newfolder", "Create a folder, e.g. documents/Notes", "safe", [path_rest], wrap(space.newfolder)),
        Tool("newfile", "Create a text file (never overwrites): <path> [text]", "safe",
             [Param("path"), Param("text", required=False, rest=True, default="")], wrap(space.newfile)),
        Tool("listfiles", "List what is inside a folder", "safe", [path_rest], wrap(space.listfiles), log=False),
        Tool("findfile", "Find files/folders by name: <n> [folder]", "safe",
             [Param("pattern"), Param("folder", required=False, default="")], wrap(space.findfile), log=False),
        Tool("readfile", "Show the start of a text file", "safe", [path_rest], wrap(space.readfile), log=False),
        Tool("renamefile", "Rename a file or folder: <path> <new name>", "confirm",
             [Param("path"), Param("newname", rest=True)], t_renamefile),
        Tool("movefile", "Move a file or folder: <from> <to>", "confirm",
             [Param("source"), Param("dest")], t_movefile),
        Tool("copyfile", "Copy a file or folder: <from> <to>", "safe",
             [Param("source"), Param("dest")], wrap(space.copyfile)),
    ]
