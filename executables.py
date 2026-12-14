import re
import bpy
# from .node_tree_compilation import clean_name

# Cache to prevent Blender's dynamic EnumProperty string garbage-collector bug
_ENUM_ITEMS_CACHE: dict[str, list[tuple[str, str, str]]] = {}

EXECUTABLES_TEXT_NAME = "tgr_executables.py"
POSSIBLE_TYPES = ('OPERATOR', 'CALLBACK')

_CLASS_RE = re.compile(r"^(\s*class\s+)([A-Za-z0-9_]*)(\s*\(.*\)\s*:.*)$")
_DEF_RE = re.compile(r"^(\s*def\s+)([A-Za-z0-9_]*)(\s*\(.*\)\s*:.*)$")
_BL_IDNAME_RE = re.compile(r"^(\s*bl_idname\s*=\s*)((['\"]).*?\3)(.*)$")
_BL_LABEL_RE = re.compile(r"^(\s*bl_label\s*=\s*)((['\"]).*?\3)(.*)$")


def parse_executable_metadata(exec_type: str, exec_id: str) -> dict[str, str] | None:
    """Parses the metadata and returns the exec_name for OPERATOR and CALLBACK types
    and returns bl_id_name and bl_label for OPERATOR type from a block
    in tgr_executables.py"""
    
    if not exec_type in POSSIBLE_TYPES:
        raise RuntimeError(f"{exec_type} type is not supported, try {POSSIBLE_TYPES!r}")
    
    text_block = bpy.data.texts.get(EXECUTABLES_TEXT_NAME)
    if not text_block or not exec_id:
        return None
    
    start_prefix = f"# [START] {exec_type}: {exec_id}"
    end_prefix = f"# [END] {exec_type}: {exec_id}"
    
    in_block = False
    metadata = {"exec_name": "", "bl_idname": "", "bl_label": ""}
    
    for line in text_block.as_string().splitlines():
        stripped = line.strip()
        if stripped.startswith(start_prefix):
            in_block = True
            if "|" in stripped:
                metadata["exec_name"] = stripped.split("|", 1)[1].strip()
            continue
        if stripped.startswith(end_prefix):
            break
        if not in_block:
            continue
        
        if exec_type == "OPERATOR":
            if meta := _BL_IDNAME_RE.match(line):
                metadata["bl_idname"] = meta.group(2).strip("'\"")
            elif meta := _BL_LABEL_RE.match(line):
                metadata["bl_label"] = meta.group(2).strip("'\"")
            elif not metadata["exec_name"] and (meta := _CLASS_RE.match(line)):
                metadata["exec_name"] = meta.group(2)
        else:
            if not metadata["exec_name"] and (meta := _DEF_RE.match(line)):
                metadata["exec_name"] = meta.group(2)
    
    return metadata if in_block else None


def sync_executable_header_in_text(node: bpy.types.Node) -> bool:
    """Updates the start header, the class/function name and label in the executables text"""
    text_block = bpy.data.texts.get(EXECUTABLES_TEXT_NAME)
    if not text_block:
        return False
    
    exec_id = getattr(node, "exec_id", "")
    clean_title = getattr(node, "exec_name", "").strip()
    if not exec_id or not clean_title:
        return False
    
    if node.bl_idname == "TGR_EX_ND_Operator":
        exec_type = "OPERATOR"
    elif node.bl_idname == "TGR_EX_ND_Callback":
        exec_type = "CALLBACK"
    else:
        return False
    
    start_prefix = f"# [START] {exec_type}: {exec_id}"
    end_prefix = f"# [END] {exec_type}: {exec_id}"
    
    lines = text_block.as_string().splitlines()
    updated_lines: list[str] = []
    in_block = False
    found_block = False
    replaced_top_def = False
    
    for line in lines:
        stripped = line.strip()
        
        if stripped.startswith(start_prefix):
            in_block = True
            found_block = True
            replaced_top_def = False
            updated_lines.append(f"# [START] {exec_type}: {exec_id} | {clean_title}")
            continue
        
        if stripped.startswith(end_prefix):
            in_block = False
            updated_lines.append(line)
            continue
        
        if in_block:
            if exec_type == "OPERATOR":
                # Only rewrite the top-level Operator class declaration, leave methods untouched
                if not replaced_top_def and (meta := _CLASS_RE.match(line)):
                    updated_lines.append(
                        f"{meta.group(1)}{node.script_class_name}{meta.group(3)}"
                    )
                    replaced_top_def = True
                    continue
                if meta := _BL_IDNAME_RE.match(line):
                    updated_lines.append(
                        f"{meta.group(1)}{node.script_idname!r}{meta.group(4)}"
                    )
                    continue
                if meta := _BL_LABEL_RE.match(line):
                    updated_lines.append(
                        f"{meta.group(1)}{node.exec_label.strip()!r}{meta.group(4)}"
                    )
                    continue
            else:
                # Only rewrite the top-level callback
                if not replaced_top_def and (meta := _DEF_RE.match(line)):
                    updated_lines.append(
                        f"{meta.group(1)}{node.script_func_name}{meta.group(3)}"
                    )
                    replaced_top_def = True
                    continue
        
        updated_lines.append(line)
    
    if not found_block:
        return False
    
    # Preserve current cursor line
    cur_line = text_block.current_line_index
    text_block.from_string("\n".join(updated_lines) + "\n")
    text_block.current_line_index = min(cur_line, max(0, len(text_block.lines) - 1))
    return True
        

def parse_executables_by_type(exec_type: str) -> list[tuple[str, str, str]]:
    """Scans tgr_executables.py for the start header"""
    
    if not exec_type in POSSIBLE_TYPES:
        raise RuntimeError(f"{exec_type} type is not supported, try {POSSIBLE_TYPES!r}")
    
    items: list[tuple[str, str, str]] = [
        ("NEW", "+ New", f"Create a new {exec_type.lower()}"),
    ]
    
    text_block = bpy.data.texts.get(EXECUTABLES_TEXT_NAME)
    if not text_block:
        _ENUM_ITEMS_CACHE[exec_type] = items
        return items
    
    prefix = f"# [START] {exec_type}:"
    for line in text_block.as_string().splitlines():
        stripped = line.strip()
        if not stripped.startswith(prefix):
            continue
        
        payload = stripped[len(prefix):].strip()
        if "|" in payload:
            exec_id, display_name = [part.strip() for part in payload.split("|", 1)]
        else:
            exec_id = payload
            display_name = payload[:8]
            
        if exec_id:
            items.append((exec_id, display_name or exec_id[:8], f"UUID: {exec_id}"))
    
    _ENUM_ITEMS_CACHE[exec_type] = items
    return items


def executable_start_line_get(exect_type: str, exec_id: str) -> int | None:
    """Returns the index of the line or None of not found"""
    text_block = bpy.data.texts.get(EXECUTABLES_TEXT_NAME)
    if not text_block or not exec_id:
        return None
    
    prefix = f"# [START] {exect_type}: {exec_id}"
    for index, line in enumerate(text_block.lines):
        if line.body.strip().startswith(prefix):
            return index
    
    return None


def executable_string_get(node: bpy.types.Node, exec_type: str) -> str:
    """Extracts the Python code for the executable chosen in the node"""
    text_block = bpy.data.texts.get(EXECUTABLES_TEXT_NAME)
    if not text_block or not node.exec_id:
        return ""
    
    start = f"# [START] {exec_type}: {node.exec_id}"
    end = f"# [END] {exec_type}: {node.exec_id}"
    
    extracted: list[str] = []
    started = False
    for line in text_block.as_string().splitlines():
        stripped = line.strip()
        if stripped.startswith(start):
            started = True
            continue
        if stripped.startswith(end):
            break
        if started:
            extracted.append(line)
    
    return "\n".join(extracted)