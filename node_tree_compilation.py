import re
import traceback
from contextlib import contextmanager
import bpy
from bpy.types import Node, NodeSocket, NodeTree


# =========================================================================
# Globals & Per-Tree Compilation State
# =========================================================================

VALID_SECTIONS = ("callbacks", "property_groups", "operators", "panels")

# Per-script runtime state:
# {
#   script_name: {
#       "namespace": dict,          # Shared globals dict across all sections
#       "pg_classes": list,         # Currently registered PropertyGroup classes
#       "pg_pointers": list[tuple], # [(bpy.types.Object | PoseBone, attr_name), ...]
#       "op_classes": list,         # Currently registered Operator classes
#       "panel_classes": list,      # Currently registered Panel classes
#   }
# }
TGR_RUNTIME_STATE: dict[str, dict] = {}


class TreeCompilationState:
    def __init__(self):
        self.sections: dict[str, str] = {}
        self.dirty_sections: set[str] = set(VALID_SECTIONS)

    def set_dirty_sections(self, *sections: str):
        for section in sections:
            if section not in VALID_SECTIONS:
                raise RuntimeError(
                    f"'{section}' is not a valid section. Expected one of {VALID_SECTIONS}")
            self.dirty_sections.add(section)

    def set_clean_sections(self, *sections: str):
        for section in sections:
            self.dirty_sections.discard(section)


TREE_COMPILATION_STATES: dict[int, TreeCompilationState] = {}


def get_tree_state(tree: NodeTree) -> TreeCompilationState:
    key = tree.as_pointer()
    if key not in TREE_COMPILATION_STATES:
        TREE_COMPILATION_STATES[key] = TreeCompilationState()

    return TREE_COMPILATION_STATES[key]


def get_cached_blender_icons() -> tuple[tuple[str, str, str, str, int]]:
    """Dynamic EnumProperty callback that displays all icons with visual previews"""
    items = bpy.types.UILayout.bl_rna.functions['label'].parameters['icon'].enum_items

    # Format: (identifier, label, description, icon_name, numeric_id)
    return tuple([
        (item.identifier, item.name, item.description, item.identifier, idx)
        for idx, item in enumerate(items)
    ])


# Cached Blender icons
BLENDER_ICONS = get_cached_blender_icons()


# =========================================================================
# Function Helpers
# =========================================================================
def clean_name(name: str) -> str:
    """Returns the given name with all non-alphanumeric characters replaced by a single underscore"""
    clean_name = re.sub(r'[^a-zA-Z0-9]+', '_', name).strip('_')

    if not clean_name:
        return "default"

    if not re.search(r'[a-zA-Z]', clean_name):
        return f"n_{clean_name}"

    return re.sub(r'^(\d+)_*(.+)$', r'\2_\1', clean_name)


def resolve_input_source(socket: NodeSocket | None) -> tuple[Node, NodeSocket] | None:
    """
    Follows a valid input link upstream passing through NodeReroutes
    Returns a tuple with the origin node and the origin socket
    or None if unlinked or invalid
    """
    visited = set()
    current_socket = socket
    
    while current_socket and current_socket.is_linked:
        link = next((l for l in current_socket.links if l.is_valid), None)
        if link is None:
            return None
        
        src_node = link.from_node
        src_socket = link.from_socket
        
        if src_node.bl_idname != "NodeReroute":
            return src_node, src_socket
        
        ptr = src_node.as_pointer()
        if ptr in visited:
            return None
        visited.add(ptr)
        current_socket = src_node.inputs[0] if src_node.inputs else None
    
    return None


def resolve_output_targets(socket: NodeSocket | None) -> list[tuple[Node, NodeSocket]]:
    """
    Walks forward from an output socket through any valid links
    and returns all reachable target node and target socket pairs
    """
    if not socket or not socket.is_linked:
        return []
    
    targets = []
    visited = set()
    stack = [socket]
    
    while stack:
        current_socket = stack.pop()
        for link in current_socket.links:
            if not link.is_valid:
                continue
            
            dst_node = link.to_node
            dst_socket = link.to_socket
            
            if dst_node.bl_idname == "NodeReroute":
                ptr = dst_node.as_pointer()
                if ptr not in visited and dst_node.outputs:
                    visited.add(ptr)
                    stack.append(dst_node.outputs[0])
            else:
                targets.append((dst_node, dst_socket))
    return targets
    

# =========================================================================
# Compiler Context and Writer
# =========================================================================

class CompilerContext:
    """Single-pass index of nodes by bl_idname + deduplication helper"""

    def __init__(self, tree, armature):
        self.tree = tree
        self.armature = armature
        self.nodes_by_type: dict[str, list[Node]] = {}

        for node in tree.nodes:
            self.nodes_by_type.setdefault(node.bl_idname, []).append(node)

    def nodes(self, bl_idname: str) -> list[Node]:
        return self.nodes_by_type.get(bl_idname, ())

    def unique_nodes(self, bl_idname: str, key_attr: str = "name") -> list[Node]:
        seen = set()
        unique = []
        for node in self.nodes(bl_idname):
            key = getattr(node, key_attr, node.name)
            if key not in seen:
                seen.add(key)
                unique.append(node)
        return unique


class Writer:
    """Manages writing the compiled code"""

    def __init__(self):
        self._lines: list[str] = []
        self._indent_level: int = 0

    @property
    def generated_code(self):
        return "\n".join(self._lines)

    def new_line(self, text: str = "") -> None:
        self._lines.append("    " * self._indent_level + text)

    def write_block(self, text_block: str) -> None:
        if not text_block:
            return
        for line in text_block.splitlines():
            self.new_line(line)

    def add_section(self, title: str) -> None:
        self.new_line(
            "# =========================================================================")
        self.new_line(f"# {title}")
        self.new_line(
            "# =========================================================================")

    def indent(self, amount: int = 1) -> None:
        self._indent_level += amount

    def dedent(self, amount: int = 1) -> None:
        if self._indent_level - amount < 0:
            raise RuntimeError("Cannot dedent below zero")
        self._indent_level -= amount

    @contextmanager
    def indented(self, amount: int = 1):
        self.indent(amount)
        try:
            yield
        finally:
            self.dedent(amount)


# =========================================================================
# Standalone Boilerplate and Registration Code Generation
# =========================================================================

def boilerplate_get(tree_context: CompilerContext) -> str:
    """Returns the boilerplate code for the generated script"""
    writer = Writer()

    writer.new_line(
        "# This script is auto-generated by the Telergy Rigger UI Compiler")
    writer.new_line("import bpy")
    writer.new_line(f"from bpy.types import PropertyGroup, Operator, Panel")
    writer.new_line("from dataclasses import dataclass")
    writer.new_line("")
    writer.add_section("GLOBAL VARIABLES")
    writer.new_line("@dataclass")
    writer.new_line("class Global_Properties:")
    with writer.indented():
        writer.new_line(f"ARMATURE_NAME: str = '{tree_context.armature.name}'")
        writer.new_line("@property")
        writer.new_line("def ARMATURE(self):")
        with writer.indented():
            writer.new_line("return bpy.data.objects[self.ARMATURE_NAME]")
        writer.new_line()
        writer.new_line("@property")
        writer.new_line("def collections_all(self):")
        with writer.indented():
            writer.new_line("return self.ARMATURE.data.collections_all")

    writer.new_line("")
    writer.new_line("GP = Global_Properties()")

    return writer.generated_code


def footer_get() -> str:
    """Returns the footer code with register/unregister, relink drivers and main execution"""
    writer = Writer()
    writer.add_section("CLASSES TO REGISTER")
    writer.new_line("CLASSES = [")
    with writer.indented():
        writer.new_line("*PG_CLASSES,")
        writer.new_line("*OP_CLASSES,")
        writer.new_line("*PANEL_CLASSES")
    writer.new_line("]")
    writer.new_line()

    writer.add_section("REGISTER AND UNREGISTER FUNCTIONS")
    writer.new_line("def register():")
    with writer.indented():
        writer.new_line("for cls in CLASSES:")
        with writer.indented():
            writer.new_line("bpy.utils.register_class(cls)")
        writer.new_line()
        writer.new_line(
            "for prop_name, pg_cls in PG_POINTER_SPECS:")
        with writer.indented():
            writer.new_line("setattr(bpy.types.Object, prop_name, bpy.props.PointerProperty(type=pg_cls))")
    writer.new_line()

    writer.new_line("def unregister():")
    with writer.indented():
        writer.new_line("for prop_name, _ in PG_POINTER_SPECS:")
        with writer.indented():
            writer.new_line("if hasattr(bpy.types.Object, prop_name):")
            with writer.indented():
                writer.new_line("delattr(bpy.types.Object, prop_name)")
        writer.new_line("for cls in reversed(CLASSES):")
        with writer.indented():
            writer.new_line("bpy.utils.unregister_class(cls)")
    writer.new_line()

    writer.add_section("DRIVERS RELINKING")
    writer.new_line("def relink_drivers():")
    with writer.indented():
        writer.new_line("if GP.ARMATURE.animation_data:")
        with writer.indented():
            writer.new_line(
                "for driver in GP.ARMATURE.animation_data.drivers:")
            with writer.indented():
                writer.new_line(
                    "driver.driver.expression = driver.driver.expression")
    writer.new_line()

    writer.add_section("MAIN EXECUTION")
    writer.new_line("if __name__ == '__main__':")
    with writer.indented():
        writer.new_line("register()")
        writer.new_line("relink_drivers()")
    writer.new_line()
    return writer.generated_code


# =========================================================================
# Compilers
# =========================================================================

class Compiler:
    """Base Compiler interface"""

    def __init__(self, tree_context):
        self.tree_context = tree_context

    def compile(self) -> str:
        raise NotImplementedError


class CallbackCompiler(Compiler):
    """Compiles the Callback nodes"""

    def compile(self) -> str:
        writer = Writer()
        writer.add_section("CALLBACKS")

        for node in self.tree_context.unique_nodes("TGR_EX_ND_Callback", key_attr="exec_id"):
            code = node.executable_string.strip()
            if code:
                writer.write_block(code)
                writer.new_line()

        return writer.generated_code


class PropertyGroupCompiler(Compiler):
    """Compiles the Property Group and Property Group Properties"""

    def compile(self) -> str:
        writer = Writer()
        writer.add_section("PROPERTY GROUPS")

        pg_cls_names: list[str] = []
        pointer_specs: list[str] = []

        for pg_node in self.tree_context.unique_nodes("TGR_PP_ND_PropertyGroup"):
            cls_name = pg_node.script_class_name
            prop_attr = pg_node.script_prop_name
            pg_cls_names.append(cls_name)
            pointer_specs.append(f"({prop_attr!r}, {cls_name})")
            writer.new_line(f"class {cls_name}(PropertyGroup):")

            fields = [
                res[0] for socket in pg_node.inputs
                if (res := resolve_input_source(socket))
            ]

            with writer.indented():
                if not fields:
                    writer.new_line("pass")
                else:
                    for field_node in fields:
                        prop_type = field_node.prop_type
                        prop_name = field_node.script_prop_name
                        params = field_node.parameters_as_string()
                        writer.new_line(
                            f"{prop_name}: bpy.props.{prop_type}({params})")

            writer.new_line()

        writer.new_line(f"PG_CLASSES = [{', '.join(pg_cls_names)}]")
        writer.new_line(f"PG_POINTER_SPECS = [{', '.join(pointer_specs)}]")

        return writer.generated_code


class OperatorCompiler(Compiler):
    """Compiles the Operator nodes"""

    def compile(self) -> str:
        writer = Writer()
        writer.add_section("OPERATORS")

        op_cls_names: list[str] = []
        for node in self.tree_context.unique_nodes("TGR_EX_ND_Operator", key_attr="exec_id"):
            code = node.executable_string.strip()
            if not code:
                continue
            cls_name = node.script_class_name
            op_cls_names.append(cls_name)
            writer.write_block(code)
            writer.new_line()

        writer.new_line(f"OP_CLASSES = [{', '.join(op_cls_names)}]")

        return writer.generated_code


class PanelCompiler(Compiler):
    """Compiles the Panel and Layout nodes"""

    def _sorted_panels(self) -> list[Node]:
        """Returns the panel nodes sorted by their index and parent order"""
        raw_panels = sorted(
            self.tree_context.unique_nodes("TGR_LY_ND_Panel", key_attr="script_class_name"),
            key=lambda n: n.index
        )
        root_panels = [panel for panel in raw_panels if panel.parent == 'NONE']
        children_panels = [
            panel for panel in raw_panels if panel.parent != 'NONE']

        ordered_panels = list(root_panels)
        placed_keys = {panel.name for panel in ordered_panels}

        remaining_children = list(children_panels)
        while remaining_children:
            progressed = False
            for child in list(remaining_children):
                if child.parent in placed_keys:
                    ordered_panels.append(child)
                    placed_keys.add(child.name)
                    remaining_children.remove(child)
                    progressed = True
            if not progressed:
                ordered_panels.extend(remaining_children)
                break

        return ordered_panels

    def compile(self) -> str:
        writer = Writer()
        writer.add_section("PANELS")

        panel_cls_names: list[str] = []
        for panel in self._sorted_panels():
            cls_name = panel.script_class_name
            panel_cls_names.append(cls_name)

            writer.new_line(f"class {cls_name}(Panel):")
            with writer.indented():
                writer.new_line(f"bl_label = {panel.panel_name.strip()!r}")
                writer.new_line(f"bl_idname = {cls_name!r}")
                writer.new_line("bl_space_type = 'VIEW_3D'")
                writer.new_line("bl_region_type = 'UI'")
                writer.new_line(
                    f"bl_category = {self.tree_context.tree.name!r}")
                if panel.script_parent_id:
                    writer.new_line(
                        f"bl_parent_id = {panel.script_parent_id!r}")
                if panel.index > 0:
                    writer.new_line(f"bl_order = {panel.index}")
                writer.new_line()

                writer.new_line("def draw(self, context):")
                with writer.indented():
                    writer.new_line("layout = self.layout")
                    writer.new_line()
                    has_items = False
                    for socket in panel.inputs:
                        if res := resolve_input_source(socket):
                            self._compile_layout_node(
                                writer, res[0], "layout", level=0)
                            has_items = True
                    if not has_items:
                        writer.new_line("pass")
            writer.new_line()

        writer.write_block(
            f"PANEL_CLASSES = [\n\t{',\n\t'.join(panel_cls_names)}\n]")
        return writer.generated_code

    def _compile_layout_node(self, writer: Writer, node: Node | None, parent_layout: str, level: int = 0) -> None:
        if not node or node.bl_idname == "TGR_LY_ND_Empty":
            return

        match node.bl_idname:
            case "TGR_LY_ND_Row":
                var = f"row_{level}"
                writer.new_line(
                    f"{var} = {parent_layout}.row(align={node.align})")
                if node.height > 0:
                    writer.new_line(f"{var}.scale_y = {node.height}")
                for socket in node.inputs:
                    if (res := resolve_input_source(socket)):
                        self._compile_layout_node(
                            writer, res[0], var, level + 1)

            case "TGR_LY_ND_Column":
                var = f"col_{level}"
                writer.new_line(
                    f"{var} = {parent_layout}.column(align={node.align})")
                if node.height > 0:
                    writer.new_line(f"{var}.scale_y = {node.height}")
                for socket in node.inputs:
                    if (res := resolve_input_source(socket)):
                        self._compile_layout_node(
                            writer, res[0], var, level + 1)

            case "TGR_LY_ND_Box":
                var = f"box_{level}"
                writer.new_line(f"{var} = {parent_layout}.box()")
                for socket in node.inputs:
                    if (res := resolve_input_source(socket)):
                        self._compile_layout_node(
                            writer, res[0], var, level + 1)

            case "TGR_LY_ND_Grid":
                var = f"grid_{level}"
                writer.new_line(f"{var} = {parent_layout}.grid_flow(columns={node.columns}, even_columns={node.even_columns}, align={node.align})")
                for socket in node.inputs:
                    if (res := resolve_input_source(socket)):
                        self._compile_layout_node(
                            writer, res[0], var, level + 1)

            case "TGR_LY_ND_Split":
                if not (
                    (left_res := resolve_input_source(node.inputs[0]))
                    and
                    (right_res := resolve_input_source(node.inputs[1]))):
                    return

                var = f"split_{level}"
                writer.new_line(
                    f"{var} = {parent_layout}.split(factor={node.factor})")
                writer.new_line(f"{var}_left = {var}.column()")
                writer.new_line(f"{var}_right = {var}.column()")
                linked_node_left = left_res[0]
                linked_node_right = right_res[0]

                left_level = level if linked_node_left.bl_idname != "TGR_LY_ND_Split" else level + 1
                self._compile_layout_node(
                    writer, linked_node_left, f"{var}_left", left_level)

                right_level = level if linked_node_right.bl_idname != "TGR_LY_ND_Split" else level + 1
                self._compile_layout_node(
                    writer, linked_node_right, f"{var}_right", right_level)

            case "TGR_FC_ND_If":
                self._compile_if(writer, node, parent_layout, level)

            case "TGR_LY_ND_BoneCollection":
                coll = node.collection_name
                text = node.alias if node.use_alias else coll
                if node.use_visibility:
                    writer.new_line(
                        f"{parent_layout}.prop(GP.ARMATURE.data.collections_all[{coll!r}], 'is_visible', text={text!r}, toggle=True)")
                if node.use_solo:
                    writer.new_line(
                        f"{parent_layout}.prop(GP.ARMATURE.data.collections_all[{coll!r}], 'is_solo', "
                        f"text='', toggle=True, icon='SOLO_ON' if GP.ARMATURE.data.collections_all[{coll!r}].is_solo else 'SOLO_OFF')"
                    )

            case "TGR_LY_ND_Separator":
                writer.new_line(f"{parent_layout}.separator()")

            case "TGR_LY_ND_Label":
                icon_code = f", icon={node.icon!r}" if node.use_icon else ""
                text_expr = self._resolve_socket_expr(node.inputs[0])
                writer.new_line(
                    f"{parent_layout}.label(text=str({text_expr}){icon_code})")

            case "TGR_LY_ND_Prop":
                self._compile_layout_prop(writer, node, parent_layout)

            case "TGR_LY_ND_Operator":
                self._compile_layout_operator(writer, node, parent_layout)

    def _compile_layout_prop(self, writer: Writer, prop_layout_node: Node, parent_layout: str) -> None:
        prop_socket = prop_layout_node.inputs.get("Prop")
        
        if not (res := resolve_input_source(prop_socket)):
            return

        src_node = res[0]
        owner_data_path = ""
        prop_id = ""

        if src_node.bl_idname == "TGR_PF_ND_Get_Property":
            field_node = src_node.current_node
            if not (
                field_node
                or not resolve_input_source(field_node.outputs[0])
            ):
                return
            pg_node = next(
                (
                    target[0]
                    for target in resolve_output_targets(field_node.outputs[0])
                    if target[0].bl_idname == "TGR_PP_ND_PropertyGroup"
                ),
                None,
            )

            if not pg_node:
                return

            pg_attr = pg_node.script_prop_name
            prop_id = field_node.script_prop_name
            owner_data_path = f"GP.ARMATURE.{pg_attr}"

        elif src_node.bl_idname == "TGR_LY_ND_CustomProp":
            if not src_node.target or not src_node.property_name:
                return

            prop_id = f'["{src_node.property_name}"]'

            if src_node.target.type == 'ARMATURE' and src_node.subtarget:
                owner_data_path = f"bpy.data.objects[{src_node.target.name!r}].pose.bones[{src_node.subtarget!r}]"
            else:
                owner_data_path = f"bpy.data.objects[{src_node.target.name!r}]"

        else:
            return

        text_socket = prop_layout_node.inputs.get("Text")
        if res := resolve_input_source(text_socket):
            text_arg = f"str({self._resolve_socket_expr(text_socket)})"
        else:
            text_arg = repr(text_socket.default_value if text_socket else "")

        kwargs = [f"text={text_arg}"]
        for socket in prop_layout_node.inputs[2:]:
            kw = socket.name.replace(" ", "_").lower()
            kwargs.append(f"{kw}={self._resolve_socket_expr(socket)}")

        writer.new_line(
            f"{parent_layout}.prop({owner_data_path}, {prop_id!r}, {', '.join(kwargs)})")
    
    def _compile_layout_operator(
        self,
        writer: Writer,
        op_layout_node: Node,
        parent_layout: str,
    ) -> None:
        op_socket = op_layout_node.inputs.get("Operator")
        if not (res := resolve_input_source(op_socket)):
            return
        
        op_node = res[0]
        if op_node.bl_idname != "TGR_EX_ND_Operator" or not op_node.exec_name.strip():
            return
        
        op_idname = f"tgr.{clean_name(op_node.exec_name).lower()}"
        kwargs: list[str] = []
        
        text_socket = op_layout_node.inputs.get("Text")
        if text_socket:
            if resolve_input_source(text_socket):
                kwargs.append(f"text=str({self._resolve_socket_expr(text_socket)})")
            else:
                kwargs.append(f"text={text_socket.default_value!r}")
        
        if op_layout_node.use_icon:
            kwargs.append(f"icon={op_layout_node.icon!r}")
        
        depress_socket = op_layout_node.inputs.get("Depress")
        depress_res = resolve_input_source(depress_socket)
        if depress_socket and (depress_res or depress_socket.default_value):
            kwargs.append(f"depress=bool({self._resolve_socket_expr(depress_socket)})")
        
        emboss_socket = op_layout_node.inputs.get("Emboss")
        emboss_res = resolve_input_source(emboss_socket)
        if emboss_socket and (emboss_res or not emboss_socket.default_value):
            kwargs.append(f"emboss=bool({self._resolve_socket_expr(emboss_socket)})")
            
        kw_string = (", " + ", ".join(kwargs)) if kwargs else ""
        writer.new_line(f"{parent_layout}.operator({op_idname!r}{kw_string})")

    def _resolve_socket_expr(self, socket: NodeSocket) -> str:
        """Resolves either a linked value/property node or the socket's default value"""
        if res := resolve_input_source(socket):
            return self._eval_value_node(res[0], res[1])
        value = getattr(socket, "default_value", None)
        if hasattr(value, "__len__") and not isinstance(value, str):
            return repr(tuple(value))
        return repr(value)

    def _eval_value_node(self, node: Node, socket: NodeSocket | None = None) -> str:
        socket_name = socket.name if socket else ""
        
        match node.bl_idname:
            case (
                "TGR_VL_ND_Float"
                | "TGR_VL_ND_Int"
                | "TGR_VL_ND_String"
                | "TGR_VL_ND_Bool"
            ):
                return repr(node.default_value)

            case "TGR_VL_ND_Float_Vector" | "TGR_VL_ND_Int_Vector" | "TGR_VL_ND_Color":
                return repr(tuple(node.default_value))

            case "TGR_PF_ND_Get_Property":
                field_node = node.current_node
                if not field_node:
                    return "''" if socket_name == "Name" else "None"
                
                if socket_name == "Name":
                    return repr(field_node.name)
                
                field_node_targets = resolve_output_targets(field_node.outputs[0])
                if not field_node_targets:
                    return "None"
                
                pg_node = next(
                    (
                        target[0] for target in field_node_targets
                        if target[0].bl_idname == "TGR_PP_ND_PropertyGroup"
                    ),
                    None,
                )
                if not pg_node:
                    return "None"

                pg_attr = pg_node.script_prop_name
                prop_id = field_node.script_prop_name
                owner_data_path = f"GP.ARMATURE.{pg_attr}"
                return f"{owner_data_path}.{prop_id}"

            case "TGR_LY_ND_CustomProp":
                if socket_name == "Name":
                    return repr(node.property_name or "")
                
                if not node.target:
                    return "None"
                if node.target.type == 'ARMATURE' and node.subtarget:
                    return f"bpy.data.objects[{node.target.name!r}].pose.bones[{node.subtarget!r}][{node.property_name!r}]"
                return f"bpy.data.objects[{node.target.name!r}][{node.property_name!r}]"
            
            case "TGR_EX_ND_Operator":
                if socket_name != "Name" and socket_name != "Label":
                    return "None"
                
                if socket_name == "Name":
                    return repr(node.exec_name)
                if socket_name == "Label":
                    return repr(node.exec_label)

            case _:
                return "None"

    def _eval_condition(self, node: Node, socket: NodeSocket) -> str | None:
        match node.bl_idname:
            case "TGR_FC_ND_Compare":
                res_a = resolve_input_source(node.inputs[0])
                res_b = resolve_input_source(node.inputs[1])
                if not (res_a and res_b):
                    return None

                value_a = self._eval_value_node(res_a[0], res_a[1])
                value_b = self._eval_value_node(res_b[0], res_b[1])

                ops = {
                    'EQUAL': '==', 'NOT_EQUAL': '!=',
                    'LESS': '<', 'GREATER': '>',
                    'LESS_EQUAL': '<=', 'GREATER_EQUAL': '>=',
                }

                if node.operation in ops:
                    return f"{value_a} {ops[node.operation]} {value_b}"
                if node.operation == 'EXPRESSION':
                    return f"({node.expression.replace('A', value_a).replace('B', value_b)})"
                return None

            case "TGR_FC_ND_And" | "TGR_FC_ND_Or":
                kw = "and" if node.bl_idname == "TGR_FC_ND_And" else "or"
                res_a = resolve_input_source(node.inputs[0])
                res_b = resolve_input_source(node.inputs[1])
                if not (res_a and res_b):
                    return None
                condition_a = self._eval_condition(
                    res_a[0], res_a[1])
                condition_b = self._eval_condition(
                    res_b[0], res_b[1])
                return f"({condition_a} {kw} ({condition_b}))" if (condition_a and condition_b) else None

            case "TGR_FC_ND_Not":
                if res := resolve_input_source(node.inputs[0]):
                    return None
                condition_a = self._eval_condition(
                    res[0], res[1])
                return f"not ({condition_a})" if condition_a else None

            case "TGR_LY_ND_BoneCollection":
                if socket.name == "Is Visible":
                    return f"GP.collections_all[{node.collection_name!r}].is_visible"
                if socket.name == "Is Solo":
                    return f"GP.collections_all[{node.collection_name!r}].is_solo"

            case "TGR_VL_ND_Bool":
                return repr(bool(node.default_value))

            case _:
                return None

    def _compile_if(self, writer: Writer, if_node: Node, parent_layout: str, level: int = 0) -> None:
        true_res = resolve_input_source(if_node.inputs[1])
        false_res = resolve_input_source(if_node.inputs[2])
        true_node = true_res[0] if true_res else None
        false_node = false_res[0] if false_res else None

        
        if not (condition_res := resolve_input_source(if_node.inputs[0])):
            branch = true_node if if_node.default_condition else false_node
            self._compile_layout_node(writer, branch, parent_layout, level)
            return

        condition = self._eval_condition(
            condition_res[0], condition_res[1])
        if not condition:
            return

        writer.new_line(f"if {condition}:")
        with writer.indented():
            if true_node and true_node.bl_idname != "TGR_LY_ND_Empty":
                self._compile_layout_node(
                    writer, true_node, parent_layout, level)
            else:
                writer.new_line("pass")

        if false_node and false_node.bl_idname != "TGR_LY_ND_Empty":
            writer.new_line("else:")
            with writer.indented():
                self._compile_layout_node(
                    writer, false_node, parent_layout, level)

# =========================================================================
# Assembler, Runtime Manager and Orchestrator
# =========================================================================


class Assembler:
    """Assembles all generated codes into a text data block"""

    def __init__(self, tree_context):
        self.tree_context = tree_context

    def assemble(self, sections: dict[str, str]) -> str:
        writer = Writer()

        # Boilerplate
        writer.write_block(boilerplate_get(self.tree_context))
        writer.new_line()

        for section_name in VALID_SECTIONS:
            if section_name in sections and sections[section_name]:
                writer.write_block(sections[section_name])
                writer.new_line()

        writer.write_block(footer_get())
        return writer.generated_code


class RuntimeManager:
    """Executes ONLY dirty section code strings in a persistent namespace"""

    def __init__(self, script_name: str):
        self.script_name = script_name
        self.state = TGR_RUNTIME_STATE.setdefault(
            script_name,
            {
                "namespace": {
                    "__name__": "__tgr_runtime__",
                    "__file__": script_name,
                    "__builtins__": __builtins__,
                },
                "initialized_globals": False,
                "pg_classes": [],
                "pg_pointers": [],
                "op_classes": [],
                "panel_classes": [],
            },
        )

    def execute_dirty_sections(
            self,
            tree_context: CompilerContext,
            sections: dict[str, str],
            dirty_sections: set[str]
    ) -> bool:
        namespace = self.state["namespace"]
        
        try:
            # Ensure imports and GP exists in the shared namespace
            if (not self.state["initialized_globals"] or
                namespace.get("GP", None) is None or
                namespace["GP"].ARMATURE_NAME != tree_context.armature.name):
                exec(boilerplate_get(tree_context), namespace)
                self.state["initialized_globals"] = True
            
            # Hot-swapped callbacks
            if "callbacks" in dirty_sections:
                exec(sections["callbacks"], namespace)
            
            # Property groups only re-registered when dirty
            if "property_groups" in dirty_sections:
                self._unregister_property_groups()
                exec(sections["property_groups"], namespace)
                self._register_property_groups(namespace)
                self._relink_drivers(namespace)
            
            # Operators only re-registered when dirty
            if "operators" in dirty_sections:
                self._unregister_classes("op_classes")
                exec(sections["operators"], namespace)
                self._register_classes("op_classes",
                                       namespace.get("OP_CLASSES", []))
            
            # Panels only re-registered when dirty
            if "panels" in dirty_sections:
                self._unregister_classes("panel_classes")
                exec(sections["panels"], namespace)
                self._register_classes("panel_classes",
                                       namespace.get("PANEL_CLASSES", []))
            
            self._redraw_viewports()
            return True
        
        except Exception as err:
            traceback.print_exc()
            print(f"[TGR Runtime Error] ({dirty_sections}): {err}")
            return False
        
    def _register_property_groups(self, namespace: dict) -> None:
        pg_classes = list(namespace.get("PG_CLASSES", []))
        for cls in pg_classes:
            bpy.utils.register_class(cls)
        self.state["pg_classes"] = pg_classes
        
        pointers = []
        for prop_name, pg_cls in namespace.get("PG_POINTER_SPECS", []):
            setattr(bpy.types.Object, prop_name, bpy.props.PointerProperty(type=pg_cls))
            pointers.append(prop_name)
        self.state["pg_pointers"] = pointers
    
    def _unregister_property_groups(self) -> None:
        for prop_name in self.state["pg_pointers"]:
           if hasattr(bpy.types.Object, prop_name):
               delattr(bpy.types.Object, prop_name)
        self.state["pg_pointers"].clear()
        
        for cls in reversed(self.state["pg_classes"]):
            try:
                bpy.utils.unregister_class(cls)
            except RuntimeError:
                pass
        self.state["pg_classes"].clear()
    
    def _register_classes(self, key: str, classes: list) -> None:
        registered = []
        for cls in classes:
            bpy.utils.register_class(cls)
            registered.append(cls)
        self.state[key] = registered
    
    def _unregister_classes(self, key: str) -> None:
        for cls in reversed(self.state[key]):
            try:
                bpy.utils.unregister_class(cls)
            except RuntimeError:
                pass
        self.state[key].clear()
    
    @staticmethod
    def _relink_drivers(namespace: dict) -> None:
        gp = namespace.get("GP")
        if gp and gp.ARMATURE_NAME in bpy.data.objects:
            armature = gp.ARMATURE
            if armature.animation_data:
                for driver in armature.animation_data.drivers:
                    driver.driver.expression = driver.driver.expression
    
    @staticmethod
    def _redraw_viewports() -> None:
        if not bpy.context.window_manager:
            return
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == 'VIEW_3D':
                    area.tag_redraw()


class Orchestrator:
    """Coordinates TreeCompilationState, selective sub-compilers, Assembler and RuntimeManager"""
    
    COMPILER_MAP = {
        "callbacks": CallbackCompiler,
        "property_groups": PropertyGroupCompiler,
        "operators": OperatorCompiler,
        "panels": PanelCompiler
    }
    
    def __init__(self, tree: NodeTree, armature: bpy.types.Object):
        self.tree = tree
        self.armature = armature
        self.script_name = f"{clean_name(tree.name).lower()}.py"
    
    def run(self, force_all: bool = False) -> bool:
        tree_state = get_tree_state(self.tree)
        
        if force_all or not tree_state.sections:
            tree_state.set_dirty_sections(*VALID_SECTIONS)
        
        dirty = set(tree_state.dirty_sections)
        if not dirty:
            return True
        
        tree_context = CompilerContext(self.tree, self.armature)
        
        # Recompile only dirty sections in dependency order
        for section_name in VALID_SECTIONS:
            if section_name in dirty:
                compiler = self.COMPILER_MAP[section_name]
                tree_state.sections[section_name] = compiler(tree_context).compile()
        
        # Update the text data-block
        full_code = Assembler(tree_context).assemble(tree_state.sections)
        text_block = bpy.data.texts.get(self.script_name) or bpy.data.texts.new(self.script_name)
        text_block.clear()
        text_block.use_module = True
        text_block.write(full_code)
        
        # Execute ONLY the dirty sections in runtime
        ok = RuntimeManager(self.script_name).execute_dirty_sections(
            tree_context=tree_context,
            sections=tree_state.sections,
            dirty_sections=dirty
        )
        if ok:
            tree_state.set_clean_sections(*dirty)
        return ok

# =========================================================================
# Debounced Entry Point
# =========================================================================

_PENDING_TREES: set[str] = set()

def _flush_pending_compiles() -> None:
    tree_names = list(_PENDING_TREES)
    _PENDING_TREES.clear()
    for name in tree_names:
        tree = bpy.data.node_groups.get(name)
        if tree:
            run_tgr_ui_generator(tree=tree, immediate=True)


def run_tgr_ui_generator(tree=None, immediate: bool = False,
                         force_all: bool = False) -> bool:
    """Schedules a debounced incremental compile or runs immediately if immediate set to True"""
    if tree is None:
        space = getattr(bpy.context, "space_data", None)
        tree = getattr(space, "edit_tree", None) if space and space.type == 'NODE_EDITOR' else None
    
    if not tree:
        return False
    
    if not immediate and not force_all:
        _PENDING_TREES.add(tree.name)
        if bpy.app.timers.is_registered(_flush_pending_compiles):
            bpy.app.timers.unregister(_flush_pending_compiles)
        bpy.app.timers.register(_flush_pending_compiles, first_interval=0.1)
        return True
    
    armature = tree.armature
    if armature is None:
        print("[TGR Auto-Compile]: No armature selected in the TGR UI tab")
        return False
    
    return Orchestrator(tree, armature).run(force_all=force_all)
    