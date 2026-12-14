import bpy
from bpy.types import Node
from dataclasses import dataclass, field
from ..node_tree_compilation import run_tgr_ui_generator, get_tree_state
from ..executables import (
    EXECUTABLES_TEXT_NAME,
    executable_start_line_get,
)

# ==========================================================
# HELPER FUNCTIONS
# ==========================================================

def _get_active_tgr_tree(context) -> bpy.types.NodeTree | None:
    """Resolves the active TGR_NT_UI tree even if invoked when not focused"""
    space = getattr(context, "space_data", None)
    if space and space.type == "NODE_EDITOR":
        tree = getattr(space, "edit_tree", None) or getattr(space, "node_tree", None)
        if tree and tree.bl_idname == "TGR_NT_UI":
            return tree
    
    if context.window_manager:
        for win in context.window_manager.windows:
            if not win.screen:
                continue
            for area in win.screen.areas:
                if area.type == "NODE_EDITOR":
                    active_space = area.spaces.active
                    tree = active_space.edit_tree or active_space.node_tree
                    if tree and tree.bl_idname == "TGR_NT_UI":
                        return tree
    
    return None


def _focus_text_editor_line(
    context,
    text_block: bpy.types.Text,
    line_index: int,
) -> None:
    """Opens or reuses a floating Text Editor window and scrolls to the line index"""
    wm = context.window_manager
    target_window = None
    target_area = None
    
    for win in wm.windows:
        if win == context.window or not win.screen:
            continue
        for area in win.screen.areas:
            if area.type == "TEXT_EDITOR":
                target_window = win
                target_area = area
                break
        if target_area:
            break
    
    spawned_new = False
    if target_area is None:
        existing_wins = set(wm.windows)
        bpy.ops.wm.window_new()
        added_wins = set(wm.windows) - existing_wins
        target_window = next(iter(added_wins), wm.windows[-1])
        target_area = target_window.screen.areas[0]
        target_area.type = "TEXT_EDITOR"
        spawned_new = True
    
    space = target_area.spaces.active
    space.text = text_block
    space.show_line_numbers = True
    space.show_syntax_highlight = True
    
    clamped_line = max(0, min(line_index, len(text_block.lines) - 1))
    text_block.select_set(clamped_line, 0, clamped_line, 0)
    text_block.current_line_index = clamped_line
    space.top = max(0, clamped_line - 2)
    target_area.tag_redraw()
    
    def _run_jump():
        if not bpy.context.window_manager.windows:
            return None
        
        for window in bpy.context.window_manager.windows:
            if not window.screen:
                continue
            for area in window.screen.areas:
                if area.type == "TEXT_EDITOR" and area.spaces.active.text == text_block:
                    region = next((r for r in area.regions if r.type == "WINDOW"), None)
                    if region:
                        with bpy.context.temp_override(
                            window=window,
                            screen=window.screen,
                            area=area,
                            region=region,
                            edit_text=text_block,
                        ):
                            try:
                                bpy.ops.text.jump(line=clamped_line + 1)
                            except RuntimeError:
                                area.spaces.active.top = max(0, clamped_line - 2)
                        area.tag_redraw()
                    return None
        return None
    
    # Give time for the new spawned window
    if spawned_new:
        bpy.app.timers.register(_run_jump, first_interval=0.05)
    else:
        _run_jump()
    

class TGR_OT_UIPicker(bpy.types.Operator):
    """Hover over any UI area to detect the area and region. Click to select it"""

    bl_idname = "tgr.ui_picker"
    bl_label = "UI Picker"
    bl_options = {'REGISTER', 'UNDO'}
    
    def modal(self, context, event):
        # Cancel on right click or escape
        if event.type in {'RIGHTMOUSE', 'ESC'}:
            context.window.cursor_set('DEFAULT')
            context.workspace.status_text_set(None)
            return {'CANCELLED'}
        
        # Logic to detect UI area under mouse cursor
        found_area = None
        found_region = None
        
        for area in context.window.screen.areas:
            for region in area.regions:
                if (region.x <= event.mouse_x <= region.x + region.width and
                    region.y <= event.mouse_y <= region.y + region.height):
                    found_area = area
                    found_region = region
                    break
            if found_area:
                break
        
        # Update status text while hovering
        if event.type == 'MOUSEMOVE':
            if found_area and found_region:
                context.workspace.status_text_set(f"Area: {found_area.type}, Region: {found_region.type}")
            else:
                context.workspace.status_text_set("Hover over a UI area...")
        
        # Confirm selection on left click
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            if found_area and found_region:
                self.view_node.space_type = found_area.type
                self.view_node.region_type = found_region.type
                # Redraw the node editor to reflect changes
                for area in context.window.screen.areas:
                    if area.type == 'NODE_EDITOR':
                        area.tag_redraw()
                self.report({'INFO'}, f"Selected Area: {found_area.type}, Region: {found_region.type}")
            else:
                self.report({'WARNING'}, "No UI area detected under cursor")
            context.window.cursor_set('DEFAULT')
            context.workspace.status_text_set(None)
            return {'FINISHED'}
        
        return {'RUNNING_MODAL'}
    
    def invoke(self, context, event):
        self.view_node = context.active_node
        context.window.cursor_set('EYEDROPPER')
        context.window_manager.modal_handler_add(self)
        context.workspace.status_text_set("Hover over a UI area and click to select. Right click or Esc to cancel.")
        return {'RUNNING_MODAL'}


@dataclass
class TGR_Panel:
    """Data structure to hold panel information"""
    name: str
    category: str
    layout_inputs: list[Node] = field(default_factory=list)


@dataclass
class TGR_Row:
    """Data structure to hold row information"""
    aligned: bool = False
    height: int = 0
    parent: object = None
    layout_inputs: list[Node] = field(default_factory=list)


@dataclass
class TGR_Column:
    """Data structure to hold column information"""
    aligned: bool = False
    width: int = 0
    parent: object = None
    layout_inputs: list[Node] = field(default_factory=list)

@dataclass
class TGR_BoneCollection:
    """Data structure to hold bone collection information"""
    name: str
    use_visibility: bool = True
    use_solo: bool = False


class TGR_OT_GenerateUI(bpy.types.Operator):
    """Generate the UI python script"""

    bl_idname = "tgr.generate_ui"
    bl_label = "Generate UI"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if context.active_object is None or context.space_data is None:
            return False
        return context.active_object.type == 'ARMATURE'

    def execute(self, context):
        success = run_tgr_ui_generator(
            _get_active_tgr_tree(context),
            immediate=True, 
            force_all=True
        )
        if success:
            self.report({'INFO'}, "UI script compiled and active.")
            return {'FINISHED'}
        else:
            self.report({'ERROR'}, "Failed to generate UI script.")
            return {'CANCELLED'}


class TGR_OT_CreateExecutable(bpy.types.Operator):
    """Create a new operator entry and execute function on the tgr_operators.py text block"""
    
    bl_idname = "tgr.create_executable"
    bl_label = "Create Executable"
    bl_options = {'REGISTER', 'UNDO'}
    
    exec_id: bpy.props.StringProperty(name="Executable ID", default="")

    def execute(self, context):
        tree = _get_active_tgr_tree(context)
        if tree is None:
            self.report({'ERROR'}, "No active TGR UI Node Tree found")
            return {'CANCELLED'}
        
        node = next(
            (n for n in tree.nodes if getattr(n, "exec_id", None) == self.exec_id),
            None,
        )
        
        if node is None:
            self.report({'ERROR'}, f"Calling node ({self.exec_id[:8]}) not found in tree")
            return {'CANCELLED'}
        
        clean_title = node.exec_name.strip()
        if not clean_title:
            self.report({'ERROR'}, "Executable name cannot be empty")
            return {'CANCELLED'}
        
        if node.bl_idname == "TGR_EX_ND_Operator":
            exec_type = "OPERATOR"
        elif node.bl_idname == "TGR_EX_ND_Callback":
            exec_type = "CALLBACK"
        else:
            self.report({'ERROR'}, f"Unsuported node type: {node.bl_idname}")
            return {'CANCELLED'}
        
        text_block = bpy.data.texts.get(EXECUTABLES_TEXT_NAME)
        if text_block is None:
            text_block = bpy.data.texts.new(EXECUTABLES_TEXT_NAME)
            text_block.from_string(
                "# Executable definitions for Telergy Rigger UI\n"
                "import bpy\n"
                "from bpy.types import Operator\n\n"
            )
        
        existing_source = text_block.as_string()
        if f"{exec_type}: {self.exec_id}" in existing_source:
            self.report({'ERROR'}, f"{exec_type} {self.exec_id[:8]!r} already exists")
            return {'CANCELLED'}
        
        start_header = f"# [START] {exec_type}: {self.exec_id} | {clean_title}"
        end_header = f"# [END] {exec_type}: {self.exec_id}"
        
        # Create the operator template
        if exec_type == "OPERATOR":
            snippet = (
                f"\n{start_header}\n"
                f"class {node.script_class_name}(Operator):\n"
                f"    bl_idname = {node.script_idname!r}\n"
                f"    bl_label = {node.exec_label!r}\n"
                f"    bl_options = {{'REGISTER', 'UNDO'}}\n\n"
                f"    @classmethod\n"
                f"    def poll(cls, context):\n"
                f"        return True\n\n"
                f"    def execute(self, context):\n"
                f"        self.report({{'INFO'}}, {f'{clean_title} executed'!r})\n"
                f"        return {{'FINISHED'}}\n"
                f"{end_header}\n"
            )
            dirty_sections = ("operators", "panels")
        else:
            snippet = (
                f"\n{start_header}\n"
                f"def {node.script_func_name}(self, context):\n"
                f"    print({f'{clean_title} callback executed'!r})\n"
                f"{end_header}\n"
            )
            dirty_sections = ("callbacks", "property_groups")

        separation = "" if (not existing_source or existing_source.endswith("\n")) else "\n"
        text_block.from_string(existing_source + separation + snippet)
        
        # Switch the node's dropdown from '+ New' to the newly created entry without re-triggering sync
        node["_is_syncing"] = True
        try:
            node.selected_executable = self.exec_id
        finally:
            node["_is_syncing"] = False

        # Compile immediately so the new operator/callback is live in the 3D Viewport
        get_tree_state(tree).set_dirty_sections(*dirty_sections)
        run_tgr_ui_generator(tree=tree, immediate=True)

        # Open or focus the floating Text Editor right at the new [START] line
        start_line = executable_start_line_get(exec_type, self.exec_id)
        if start_line is not None:
            _focus_text_editor_line(context, text_block, start_line)

        return {'FINISHED'}


class TGR_OT_EditExecutable(bpy.types.Operator):
    """Opens a text editor window at the position of the selected executable"""
    
    bl_idname = "tgr.edit_executable"
    bl_label = "Edit Executable"
    bl_options = {'INTERNAL'}
    
    exec_id: bpy.props.StringProperty(name="Executable ID")
    exec_type: bpy.props.StringProperty(name="Executable Type")
    
    def execute(self, context):
        text_block = bpy.data.texts.get(EXECUTABLES_TEXT_NAME)
        if text_block is None:
            self.report({'ERROR'}, f"{EXECUTABLES_TEXT_NAME!r} text not found")
            return {'CANCELLED'}
        
        start_line = executable_start_line_get(self.exec_type, self.exec_id)
        if start_line is None:
            self.report(
                {'ERROR'},
                f"{self.exec_type.capitalize()} ({self.exec_id[:8]})not found"
            )
            return {'CANCELLED'}
        
        _focus_text_editor_line(context, text_block, start_line)        
        return {"FINISHED"}


class TGR_OT_ReloadExecutable(bpy.types.Operator):
    """Syncs manual metadata edits from tgr_executables.py"""
    bl_idname = "tgr.reload_executable"
    bl_label = "Reload Executable"
    bl_options = {'INTERNAL'}
    
    exec_type: bpy.props.StringProperty(name="Executable Type")
    
    def execute(self, context):
        tree = _get_active_tgr_tree(context)
        if tree is None:
            self.report({'ERROR'}, "No active TGR UI Node Tree Found")
            return {'CANCELLED'}
        
        state = get_tree_state(tree)
        if self.exec_type == 'OPERATOR':
            state.set_dirty_sections("operators")
        else:
            state.set_dirty_sections("callbacks", "property_groups")
        
        run_tgr_ui_generator(tree, immediate=True)
        return {'FINISHED'}
        
        
