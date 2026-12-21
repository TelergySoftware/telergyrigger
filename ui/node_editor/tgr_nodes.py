import bpy
from bpy.types import Node, NodeTree
from idprop.types import IDPropertyArray
from bpy.props import (
    FloatProperty,
    IntProperty,
    StringProperty,
    BoolProperty,
    FloatVectorProperty,
    IntVectorProperty,
    EnumProperty,
    PointerProperty,
)

from uuid import uuid4

from ...node_tree_compilation import (
    BLENDER_ICONS,
    get_tree_state,
    run_tgr_ui_generator,
    clean_name,
    resolve_input_source,
    resolve_output_targets,
)

from ...executables import (
    executable_string_get,
    parse_executables_by_type,
    parse_executable_metadata,
    executable_start_line_get,
    sync_executable_header_in_text,
)

from .tgr_node_tree import TGR_NT_UI, is_socket_link_compatible


def compile_panels(self, context):
    tree_state = get_tree_state(self.id_data)
    tree_state.set_dirty_sections("panels")
    run_tgr_ui_generator(self.id_data)


def compile_props(self, context):
    tree_state = get_tree_state(self.id_data)
    tree_state.set_dirty_sections("property_groups", "panels", "operators")
    run_tgr_ui_generator(self.id_data)


def compile_callbacks(self, context):
    tree_state = get_tree_state(self.id_data)
    tree_state.set_dirty_sections("callbacks")
    run_tgr_ui_generator(self.id_data)


def compile_operators(self, context):
    tree_state = get_tree_state(self.id_data)
    tree_state.set_dirty_sections("operators", "panels")
    run_tgr_ui_generator(self.id_data)


# ===========================================================
# CACHE
# ===========================================================
_property_catalogs: dict[int, dict[str, Node]] = {}


def build_catalog(tree: NodeTree) -> dict[str, Node]:
    catalog = {}
    property_nodes = (
        "TGR_PF_ND_Bool",
        "TGR_PF_ND_Color",
        "TGR_PF_ND_Enum",
        "TGR_PF_ND_Float",
        "TGR_PF_ND_Int",
        "TGR_PF_ND_Object",
        "TGR_PF_ND_String",
        "TGR_PF_ND_Vector"
    )
    for node in tree.nodes:
        if node.bl_idname not in property_nodes:
            continue

        out_targets = resolve_output_targets(node.outputs[0])
        if not any(
            target[0].bl_idname == "TGR_PP_ND_PropertyGroup" for target in out_targets
        ):
            continue

        catalog[node.field_id] = node

    return catalog


def get_property_catalog(tree: NodeTree) -> dict[str, Node]:
    key = tree.as_pointer()

    if key not in _property_catalogs:
        _property_catalogs[key] = build_catalog(tree)

    return _property_catalogs[key]


def invalidate_property_catalog(tree: NodeTree) -> None:
    key = tree.as_pointer()

    if key in _property_catalogs:
        del _property_catalogs[key]

# ===========================================================
# Helper Functions
# ===========================================================

def _sync_dynamic_inputs(
     node: Node,
     socket_type: str,
     prefix: str,
     min_inputs: int = 1,
     pad_width: int = 2,
 ) -> None:
    """Crash-safe helper for growing/shrinking dynaming input sockets"""
    if not node.inputs:
        return
    
    last_socket = node.inputs[-1]
    should_grow = (
        last_socket.is_linked
        and bool(last_socket.links)
        and is_socket_link_compatible(last_socket.links[0].from_socket, last_socket)
    )
    del last_socket  # Releasing C RNA pointer before mutating node.inputs
    
    if should_grow:
        new_index = len(node.inputs) + 1 - (min_inputs - 1)
        node.inputs.new(socket_type, f"{prefix} {new_index:0{pad_width}}")
        return
    
    while (
        len(node.inputs) > min_inputs 
        and not node.inputs[-1].is_linked
        and not node.inputs[-2].is_linked
    ):
        node.inputs.remove(node.inputs[-1])

# ===========================================================
# VALUE NODES
# ===========================================================


class TGR_VL_ND_Float(Node):
    bl_idname = "TGR_VL_ND_Float"
    bl_label = "Float Value"
    bl_icon = 'EVENT_V'

    default_value: FloatProperty(name="Value", default=0.0,
                                 update=compile_panels)

    def init(self, context):
        self.outputs.new('NodeSocketFloat', "Value")

    def draw_buttons(self, context, layout):
        layout.prop(self, "default_value", text="")


class TGR_VL_ND_Int(Node):
    bl_idname = "TGR_VL_ND_Int"
    bl_label = "Integer Value"
    bl_icon = 'EVENT_V'

    default_value: IntProperty(name="Value", default=0, update=compile_panels)

    def init(self, context):
        self.outputs.new('NodeSocketInt', "Value")

    def draw_buttons(self, context, layout):
        layout.prop(self, "default_value", text="")


class TGR_VL_ND_String(Node):
    bl_idname = "TGR_VL_ND_String"
    bl_label = "String Value"
    bl_icon = 'EVENT_V'

    default_value: StringProperty(name="Value", default="",
                                  update=compile_panels)

    def init(self, context):
        self.outputs.new('NodeSocketString', "Value")

    def draw_buttons(self, context, layout):
        layout.prop(self, "default_value", text="", placeholder="Text")


class TGR_VL_ND_Bool(Node):
    bl_idname = "TGR_VL_ND_Bool"
    bl_label = "Bool Value"
    bl_icon = 'EVENT_V'

    default_value: BoolProperty(
        name="Value", default=False, update=compile_panels)

    def init(self, context):
        self.outputs.new('NodeSocketBool', "Value")

    def draw_buttons(self, context, layout):
        layout.prop(self, "default_value",
                    text=f"{"True" if self.default_value else "False"}", toggle=True)


class TGR_VL_ND_Float_Vector(Node):
    bl_idname = "TGR_VL_ND_Float_Vector"
    bl_label = "Float Vector Value"
    bl_icon = 'EVENT_V'

    default_value: FloatVectorProperty(name="Value", default=(0.0, 0.0, 0.0),
                                       update=compile_panels)

    def init(self, context):
        self.outputs.new('NodeSocketVector', "Value")

    def draw_buttons(self, context, layout):
        col = layout.column(align=True)
        col.prop(self, "default_value", text="")


class TGR_VL_ND_Int_Vector(Node):
    bl_idname = "TGR_VL_ND_Int_Vector"
    bl_label = "Integer Vector Value"
    bl_icon = 'EVENT_V'

    default_value: IntVectorProperty(name="Value", default=(0, 0, 0),
                                     update=compile_panels)

    def init(self, context):
        self.outputs.new('NodeSocketVector', "Value")

    def draw_buttons(self, context, layout):
        col = layout.column(align=True)
        col.prop(self, "default_value", text="")


class TGR_VL_ND_Color(Node):
    bl_idname = "TGR_VL_ND_Color"
    bl_label = "Color Value"
    bl_icon = 'EVENT_V'

    default_value: FloatVectorProperty(name="Color", default=(0.5, 0.5, 0.5),
                                       subtype='COLOR', update=compile_panels)

    def init(self, context):
        self.outputs.new('NodeSocketColor', "Color")

    def draw_buttons(self, context, layout):
        layout.prop(self, "default_value", text="")


# ===========================================================
# PROPERTY FIELD NODES
# ===========================================================
class TGR_PF_ND_Get_Property(Node):
    bl_idname = "TGR_PF_ND_Get_Property"
    bl_label = "Get Property"
    bl_icon = "EVENT_F"

    def _get_property_enum_items(self, context) -> list[tuple[str, str, str]]:
        """Dynamically generate enum items based on the property nodes available in the data tree"""
        items = [("NONE", "None", "")]
        for node_id, node in get_property_catalog(self.id_data).items():
            items.append((node_id, node.name, node.description))
        return items

    def _enum_update(self, context):

        if not any(socket.is_linked for socket in self.outputs):
            return

        out_targets = resolve_output_targets(self.outputs[0])
        for target in out_targets:
            if target[0].bl_idname == "TGR_LY_ND_Prop":
                target[0].update()
        
        compile_panels(self, context)

    @property
    def current_node(self) -> Node | None:
        return get_property_catalog(self.id_data).get(self.property_enum)

    property_enum: EnumProperty(name="Property",
                                items=_get_property_enum_items,
                                update=_enum_update)

    def init(self, context):
        self.outputs.new('TGR_SKT_Property', "Prop")
        self.outputs.new('NodeSocketString', "Name")
    
    def draw_buttons(self, context, layout):
        layout.prop(self, "property_enum")


class BasePropertyNode(Node):
    """Base class for all data tree nodes"""
    name: StringProperty(name="Name", default="", update=compile_props)
    description: StringProperty(name="Description",
                                default="",
                                update=compile_props)
    overridable: BoolProperty(name="Overridable", default=False,
                              description="Whether this property can be overridden")
    field_id: StringProperty(options={"HIDDEN"})

    def copy(self, node):
        self.field_id = uuid4().hex
        invalidate_property_catalog(self.id_data)

    def free(self):
        invalidate_property_catalog(self.id_data)

    def _init_field(self):
        self.field_id = uuid4().hex
        invalidate_property_catalog(self.id_data)
    
    def _update_param_get(self) -> str:
        """Returns the update parameter if a Callback node is linked"""
        update_socket = self.inputs.get("Update")
        if update_socket and update_socket.is_linked:
            cb_node = update_socket.links[0].from_node
            if cb_node.bl_idname == "TGR_EX_ND_Callback" and cb_node.exec_name.strip():
                return f", update=lambda self, context: {cb_node.script_func_name}(self, context)"
        return ""

    def parameters_as_string(self):
        raise NotImplementedError(
            "This method should be implemented in subclasses"
            " to return the parameters as a string for code generation.")

    @property
    def prop_type(self) -> str:
        """Returns the property type to be used in the generated code"""
        raise NotImplementedError(
            "This method should be implemented in subclasses")
    
    @property
    def script_prop_name(self) -> str:
        """Returns the clean property script name"""
        return clean_name(self.name.lower())


class TGR_PF_ND_Float(BasePropertyNode):
    bl_idname = "TGR_PF_ND_Float"
    bl_label = "Float"
    bl_icon = 'EVENT_F'

    default_value: FloatProperty(name="Value",
                                 default=0.0,
                                 description="Default value for the float output",
                                 update=compile_props)
    min_value: FloatProperty(name="Min Value", default=0.0,
                             description="Minimum value for the float output",
                             update=compile_props)
    max_value: FloatProperty(name="Max Value", default=1.0,
                             description="Maximum value for the float output",
                             update=compile_props)
    subtype: EnumProperty(name="Subtype",
                          description="Unit used for the float value in UI",
                          items=(('FACTOR', 'Factor', ''),
                                 ('PERCENTAGE', 'Percentage', ''),
                                 ('METRIC', 'Metric', '')))

    def init(self, context):
        self._init_field()
        self.outputs.new('TGR_SKT_Property', "Prop")
        self.inputs.new('TGR_SKT_Executable', "Update")

    def draw_buttons(self, context, layout):
        layout.prop(self, "name", text="", placeholder="Name")
        layout.prop(self, "description", text="", placeholder="Description")
        layout.prop(self, "default_value", text="Value")
        layout.prop(self, "min_value", text="Min")
        layout.prop(self, "max_value", text="Max")

    def parameters_as_string(self):
        return (
            f"name='{self.name}', default={self.default_value}, "
            f"min={self.min_value}, max={self.max_value}, "
            f"description='{self.description}'{self._update_param_get()}"
        )
    
    @property
    def prop_type(self) -> str:
        return "FloatProperty"


class TGR_PF_ND_Int(BasePropertyNode):
    bl_idname = "TGR_PF_ND_Int"
    bl_label = "Integer"
    bl_icon = 'EVENT_I'

    default_value: IntProperty(name="Value", default=0,
                               description="Default value for the integer output",
                               update=compile_props)
    min_value: IntProperty(name="Min Value", default=0,
                           description="Minimum value for the integer output",
                           update=compile_props)
    max_value: IntProperty(name="Max Value", default=100,
                           description="Maximum value for the integer output",
                           update=compile_props)

    def init(self, context):
        self._init_field()
        self.outputs.new('TGR_SKT_Property', "Prop")
        self.inputs.new('TGR_SKT_Executable', "Update")

    def draw_buttons(self, context, layout):
        layout.prop(self, "name", text="", placeholder="Name")
        layout.prop(self, "description", text="", placeholder="Description")
        layout.prop(self, "default_value", text="Value")
        layout.prop(self, "min_value", text="Min")
        layout.prop(self, "max_value", text="Max")

    def parameters_as_string(self):
        return (
            f"name='{self.name}', default={self.default_value}, "
            f"min={self.min_value}, max={self.max_value}, "
            f"description='{self.description}'{self._update_param_get()}"
        )
        
    @property
    def prop_type(self) -> str:
        return "IntProperty"


class TGR_PF_ND_String(BasePropertyNode):
    bl_idname = "TGR_PF_ND_String"
    bl_label = "String"
    bl_icon = 'EVENT_S'

    default_value: StringProperty(name="Value", default="",
                                  description="Default value for the string output",
                                  update=compile_props)

    def init(self, context):
        self._init_field()
        self.outputs.new('TGR_SKT_Property', "Prop")
        self.inputs.new('TGR_SKT_Executable', "Update")

    def draw_buttons(self, context, layout):
        layout.prop(self, "name", text="", placeholder="Name")
        layout.prop(self, "description", text="", placeholder="Description")
        layout.prop(self, "default_value", text="", placeholder="String Value")

    def parameters_as_string(self):
        return (
            f"name='{self.name}', default='{self.default_value}', "
            f"description='{self.description}'{self._update_param_get()}"
        )
        
    @property
    def prop_type(self) -> str:
        return "StringProperty"


class TGR_PF_ND_Bool(BasePropertyNode):
    bl_idname = "TGR_PF_ND_Bool"
    bl_label = "Boolean"
    bl_icon = 'EVENT_B'

    default_value: BoolProperty(name="Value", default=False,
                                description="Default value for the boolean output",
                                update=compile_props)

    def init(self, context):
        self._init_field()
        self.outputs.new('TGR_SKT_Property', "Prop")
        self.inputs.new('TGR_SKT_Executable', "Update")

    def draw_buttons(self, context, layout):
        layout.prop(self, "name", text="", placeholder="Name")
        layout.prop(self, "description", text="", placeholder="Description")
        layout.prop(self, "default_value", text="Value")

    def parameters_as_string(self):
        return (
            f"name='{self.name}', default={self.default_value}, "
            f"description='{self.description}'{self._update_param_get()}"
        )

    @property
    def prop_type(self) -> str:
        return "BoolProperty"


class TGR_PF_ND_Vector(BasePropertyNode):
    bl_idname = "TGR_PF_ND_Vector"
    bl_label = "Vector"
    bl_icon = 'EVENT_V'

    default_value: FloatVectorProperty(name="Value", default=(0.0, 0.0, 0.0),
                                       description="Default value for the vector output",
                                       update=compile_props)
    min_value: FloatProperty(name="Min Value", default=0.0,
                             description="Minimum value for the vector output",
                             update=compile_props)
    max_value: FloatProperty(name="Max Value", default=1.0,
                             description="Maximum value for the vector output",
                             update=compile_props)

    def init(self, context):
        self._init_field()
        self.outputs.new('TGR_SKT_Property', "Prop")
        self.inputs.new('TGR_SKT_Executable', "Update")

    def draw_buttons(self, context, layout):
        layout.prop(self, "name", text="", placeholder="Name")
        layout.prop(self, "description", text="", placeholder="Description")
        col = layout.column(align=True)
        col.prop(self, "default_value")
        col.separator()
        col.prop(self, "min_value")
        col.prop(self, "max_value")

    def parameters_as_string(self):
        return (
            f"name='{self.name}', default={tuple(self.default_value)}, "
            f"min={self.min_value}, max={self.max_value}, "
            f"description='{self.description}'{self._update_param_get()}"
        )

    @property
    def prop_type(self) -> str:
        return "FloatVectorProperty"


class TGR_PF_ND_Color(BasePropertyNode):
    bl_idname = "TGR_PF_ND_Color"
    bl_label = "Color"
    bl_icon = 'IMAGE_RGB_ALPHA'

    default_value: FloatVectorProperty(name="Value", subtype='COLOR', default=(
        1.0, 1.0, 1.0), description="Default value for the color output", update=compile_props)

    def init(self, context):
        self._init_field()
        self.outputs.new('TGR_SKT_Property', "Prop")
        self.inputs.new('TGR_SKT_Executable', "Update")

    def draw_buttons(self, context, layout):
        layout.prop(self, "name", text="", placeholder="Name")
        layout.prop(self, "description", text="", placeholder="Description")
        layout.prop(self, "default_value", text="")

    def parameters_as_string(self):
        return (
            f"name='{self.name}', default={tuple(self.default_value)}, "
            f"subtype='COLOR', "
            f"description='{self.description}'{self._update_param_get()}"
        )

    @property
    def prop_type(self) -> str:
        return "FloatVectorProperty"


class TGR_PF_ND_Enum(BasePropertyNode):
    bl_idname = "TGR_PF_ND_Enum"
    bl_label = "Enum"
    bl_icon = 'LINENUMBERS_OFF'

    def init(self, context):
        self._init_field()
        self.inputs.new('TGR_SKT_Executable', "Update")
        self.inputs.new('TGR_SKT_EnumItem', "Item 01")
        self.outputs.new('TGR_SKT_Property', "Prop")

    def update(self):
        _sync_dynamic_inputs(self, 'TGR_SKT_EnumItem', "Item", min_inputs=2)
        compile_props(self, bpy.context)

    def draw_buttons(self, context, layout):
        layout.prop(self, "name", text="", placeholder="Name")
        layout.prop(self, "description", text="", placeholder="Description")

    def parameters_as_string(self):
        items = []
        for input_socket in self.inputs:
            if input_socket.bl_idname == 'TGR_SKT_EnumItem' and input_socket.is_linked:
                enum_node = input_socket.links[0].from_node
                items.append(
                    (enum_node.name.upper(), enum_node.name, enum_node.description))
        return (
            f"name='{self.name}', description='{self.description}', "
            f"items={items}, default='{items[0][0] if items else None}'"
            f"{self._update_param_get()}"
        )

    @property
    def prop_type(self) -> str:
        return "EnumProperty"


class TGR_PF_ND_EnumItem(BasePropertyNode):
    bl_idname = "TGR_PF_ND_EnumItem"
    bl_label = "Enum Item"
    bl_icon = 'LINENUMBERS_ON'

    def init(self, context):
        self.outputs.new('TGR_SKT_EnumItem', "Item")

    def draw_buttons(self, context, layout):
        layout.prop(self, "name", text="", placeholder="Name")
        layout.prop(self, "description", text="", placeholder="Description")

    def parameters_as_string(self):
        return f"name='{self.name}', description='{self.description}'"

    @property
    def prop_type(self) -> str:
        return "EnumItem"


class TGR_PF_ND_Object(BasePropertyNode):
    bl_idname = "TGR_PF_ND_Object"
    bl_label = "Object"
    bl_icon = 'OBJECT_DATAMODE'

    default_value: PointerProperty(name="Value", type=bpy.types.Object,
                                   description="Default value for the object output", update=compile_props)

    def init(self, context):
        self._init_field()
        self.outputs.new('TGR_SKT_Property', "Prop")
        self.inputs.new('TGR_SKT_Executable', "Update")

    def draw_buttons(self, context, layout):
        layout.prop(self, "name", text="", placeholder="Name")
        layout.prop(self, "description", text="", placeholder="Description")
        layout.prop(self, "default_value", text="", placeholder="Object Value")

    def parameters_as_string(self):
        return (
            f"name='{self.name}', description='{self.description}', "
            f"type=bpy.types.Object{self._update_param_get()}"
        )

    @property
    def prop_type(self) -> str:
        return "PointerProperty"


# ===========================================================
# PROPERTY GROUP NODE
# ===========================================================
class TGR_PP_ND_PropertyGroup(Node):
    bl_idname = "TGR_PP_ND_PropertyGroup"
    bl_label = "Property Group"
    bl_icon = 'GROUP'

    name: StringProperty(name="Name", default="Rig Data",
                         description="Name of the property group", update=compile_props)

    @property
    def script_class_name(self) -> str:
        return f"TGR_PG_{clean_name(self.name.strip())}"
    
    @property
    def script_prop_name(self) -> str:
        return clean_name(self.name.strip().lower())
    
    def init(self, context):
        self.inputs.new('TGR_SKT_Property', "Property 01")

    def update(self):

        invalidate_property_catalog(self.id_data)

        _sync_dynamic_inputs(self, 'TGR_SKT_Property', "Property")

    def draw_buttons(self, context, layout):
        layout.prop(self, "name", text="", placeholder="Name")

# ===========================================================
# EXECUTABLE NODES
# ===========================================================


def _on_operator_meta_update(self, context):
    if getattr(self, "_is_syncing", False):
        return
    
    if self.exists_in_text and self.exec_name.strip():
        sync_executable_header_in_text(self)
        
        if self.id_data:
            for other in self.id_data.nodes:
                if (
                    other != self
                    and other.bl_idname == self.bl_idname
                    and other.exec_id == self.exec_id
                ):
                    other["_is_syncing"] = True
                    other.exec_name = self.exec_name
                    other.exec_label = self.exec_label
                    other["_is_syncing"] = False
    
    compile_operators(self, context)


class TGR_EX_ND_Operator(Node):
    bl_idname = "TGR_EX_ND_Operator"
    bl_label = "Operator"
    bl_icon = 'PLAY'
    
    def _get_operator_items(self, context):
        return parse_executables_by_type("OPERATOR")
    
    def _on_selection_change(self, context):
        self["_is_syncing"] = True
        try:
            if self.selected_executable == "NEW":
                self.exec_id = uuid4().hex
                self.exec_name = ""
                self.exec_label = ""
            else:
                self.exec_id = self.selected_executable
                metadata = parse_executable_metadata("OPERATOR", self.exec_id)
                if metadata:
                    self.exec_name = metadata["exec_name"]
                    self.exec_label = metadata["bl_label"] or metadata["exec_name"]
        finally:
            self["_is_syncing"] = False
        
        if self.selected_executable != "NEW":
            compile_operators(self, context)

    selected_executable: EnumProperty(
        name="Operator",
        items = _get_operator_items,
        default=0,
        update=_on_selection_change,
    )
    exec_id: StringProperty(
        name="Executable ID",
        default="",
        options={"HIDDEN"}
    )
    exec_name: StringProperty(
        name="Name",
        default="",
        description="Name of the operator",
        update=_on_operator_meta_update
    )
    exec_label: StringProperty(
        name="Label",
        default="",
        description="Label for the operator, used for search with F3",
        update=_on_operator_meta_update
    )

    @property
    def executable_string(self) -> str:
        """Returns the executable string for the execute method"""
        return executable_string_get(self, "OPERATOR")

    @property
    def exists_in_text(self) -> bool:
        return executable_start_line_get("OPERATOR", self.exec_id) is not None
    
    @property
    def script_class_name(self) -> str:
        return f"TGR_OT_{clean_name(self.exec_name.strip())}"
    
    @property
    def script_idname(self) -> str:
        return f"tgr.{clean_name(self.exec_name.strip()).lower()}"

    def init(self, context):
        self.exec_id = uuid4().hex
        self.outputs.new('TGR_SKT_Executable', "Executable")
        self.outputs.new('NodeSocketString', "Name")
        self.outputs.new('NodeSocketString', "Label")

    def copy(self, node):
        if self.selected_executable == "NEW" and not node.exists_in_text:
            self.exec_id = uuid4().hex

    def draw_buttons(self, context, layout):
        layout.prop(self, "selected_executable", text="")
        
        col = layout.column(align=True)
        col.prop(self, "exec_name", text="", placeholder="Name")
        col.prop(self, "exec_label", text="", placeholder="Label")
        
        if not self.exists_in_text:
            row = layout.row()
            row.enabled = bool(self.exec_name.strip())
            op = row.operator(
                "tgr.create_executable",
                text="Create",
                icon='ADD',
            )
            op.exec_id = self.exec_id
            
        else:
            row = layout.row(align=True)
            edit_op = row.operator(
                "tgr.edit_executable",
                text="Edit",
                icon='TEXT',
            )
            edit_op.exec_id = self.exec_id
            edit_op.exec_type = "OPERATOR"
            
            reload_op = row.operator(
                "tgr.reload_executable",
                text="Reload",
                icon='FILE_REFRESH',
            )
            reload_op.exec_type = "OPERATOR"


def _on_callback_meta_update(self, context):
    if getattr(self, "_is_syncing", False):
        return
    
    if self.exists_in_text and self.exec_name.strip():
        sync_executable_header_in_text(self)
        
        if self.id_data:
            for other in self.id_data.nodes:
                if (
                    other != self
                    and other.bl_idname == self.bl_idname
                    and other.exec_id == self.exec_id
                ):
                    other["_is_syncing"] = True
                    other.exec_name = self.exec_name
                    other["_is_syncing"] = False
    
    tree = self.id_data
    get_tree_state(tree).set_dirty_sections("callbacks", "property_groups")
    run_tgr_ui_generator(tree)


class TGR_EX_ND_Callback(Node):
    bl_idname = "TGR_EX_ND_Callback"
    bl_label = "Callback"
    bl_icon = 'PLAY'
    
    def _get_callback_items(self, context):
        return parse_executables_by_type("CALLBACK")
    
    def _on_selection_change(self, context):
        self["_is_syncing"] = True
        try:
            if self.selected_executable == "NEW":
                self.exec_id = uuid4().hex
                self.exec_name = ""
            else:
                self.exec_id = self.selected_executable
                metadata = parse_executable_metadata("CALLBACK", self.exec_id)
                if metadata:
                    self.exec_name = metadata["exec_name"]
        finally:
            self["_is_syncing"] = False
        
        if self.selected_executable != "NEW":
            compile_callbacks(self, context)

    selected_executable: EnumProperty(
        name="Callback",
        items=_get_callback_items,
        default=0,
        update=_on_selection_change,
    )
    exec_name: StringProperty(
        name="Name",
        default="",
        description="Name of the callback",
        update=_on_callback_meta_update
    )
    exec_id: StringProperty(
        name="Executable ID",
        default="",
        options={"HIDDEN"}
    )

    @property
    def executable_string(self) -> str:
        """Returns the executable string for the execute method"""
        return executable_string_get(self, "CALLBACK")
    
    @property
    def exists_in_text(self):
        return executable_start_line_get("CALLBACK", self.exec_id) is not None
    
    @property
    def script_func_name(self) -> str:
        return clean_name(self.exec_name.strip().lower())

    def init(self, context):
        self.exec_id = uuid4().hex
        self.outputs.new('TGR_SKT_Executable', "Executable")

    def copy(self, node):
        if self.selected_executable == "NEW" and not node.exists_in_text:
            self.exec_id = uuid4().hex

    def draw_buttons(self, context, layout):
        layout.prop(self, "selected_executable", text="")
        layout.prop(self, "exec_name", text="", placeholder="Name")
        
        if not self.exists_in_text:
            row = layout.row()
            row.enabled = bool(self.exec_name.strip())
            op = row.operator(
                "tgr.create_executable",
                text="Create",
                icon="ADD"
            )
            op.exec_id = self.exec_id
        
        else:
            row = layout.row(align=True)
            edit_op = row.operator(
                "tgr.edit_executable",
                text="Edit",
                icon="TEXT",
            )
            edit_op.exec_id = self.exec_id
            edit_op.exec_type = "CALLBACK"
            
            reload_op = row.operator(
                "tgr.reload_executable",
                text="Reload",
                icon="FILE_REFRESH"
            )
            reload_op.exec_type = "CALLBACK"
            
# ==========================================================
# Layout Nodes
# ==========================================================


class BaseDynamicLayoutNode(Node):

    default_input_type = 'TGR_SKT_Layout'

    def update(self):
        _sync_dynamic_inputs(self, self.default_input_type, "Item")


class TGR_LY_ND_Row(BaseDynamicLayoutNode):
    bl_idname = "TGR_LY_ND_Row"
    bl_label = "Row"
    bl_icon = 'ALIGN_JUSTIFY'

    align: BoolProperty(name="Align", default=False,
                        description="Align items in the row", update=compile_panels)
    height: IntProperty(name="Height", default=0, min=0,
                        description="Height of the row (0 for automatic)", update=compile_panels)

    def init(self, context):
        self.outputs.new('TGR_SKT_Layout', "Layout")
        self.inputs.new('TGR_SKT_Layout', "Item 01")

    def draw_buttons(self, context, layout):
        layout.prop(self, "align", text="Align", toggle=True)
        layout.prop(self, "height", text="Height")


class TGR_LY_ND_Column(BaseDynamicLayoutNode):
    bl_idname = "TGR_LY_ND_Column"
    bl_label = "Column"
    bl_icon = 'ALIGN_JUSTIFY'

    align: BoolProperty(name="Align", default=False,
                        description="Align items in the column", update=compile_panels)
    height: IntProperty(name="Height", default=0, min=0,
                        description="Height of the column (0 for automatic)", update=compile_panels)

    def init(self, context):
        self.outputs.new('TGR_SKT_Layout', "Layout")
        self.inputs.new('TGR_SKT_Layout', "Item 001")

    def draw_buttons(self, context, layout):
        layout.prop(self, "align", text="Align", toggle=True)
        layout.prop(self, "height", text="Height")


class TGR_LY_ND_Box(BaseDynamicLayoutNode):
    bl_idname = "TGR_LY_ND_Box"
    bl_label = "Box"
    bl_icon = 'ALIGN_JUSTIFY'

    def init(self, context):
        self.outputs.new('TGR_SKT_Layout', "Layout")
        self.inputs.new('TGR_SKT_Layout', "Item 001")


class TGR_LY_ND_Split(Node):
    bl_idname = "TGR_LY_ND_Split"
    bl_label = "Split"
    bl_icon = 'ALIGN_JUSTIFY'

    factor: FloatProperty(name="Factor",
                          default=0.5,
                          min=0.0,
                          max=1.0,
                          subtype='FACTOR',
                          description="Width ratio of the left side (0.0 for auto-balance)",
                          update=compile_panels)

    def init(self, context):
        self.outputs.new('TGR_SKT_Layout', "Layout")
        self.inputs.new('TGR_SKT_Layout', "Item 001")
        self.inputs.new('TGR_SKT_Layout', "Item 002")

    def draw_buttons(self, context, layout):
        layout.prop(self, "factor", text="Factor")


class TGR_LY_ND_Grid(BaseDynamicLayoutNode):
    bl_idname = "TGR_LY_ND_Grid"
    bl_label = "Grid"
    bl_icon = 'ALIGN_JUSTIFY'

    columns: IntProperty(
        name="Columns",
        default=2,
        min=0,
        description="Number of columns (0 for auto-fit)",
        update=compile_panels
    )
    even_columns: BoolProperty(
        name="Even Columns",
        default=True,
        description="Keep all the columns with the same width",
        update=compile_panels
    )
    align: BoolProperty(
        name="Align",
        default=False,
        description="Remove spaces between layout items",
        update=compile_panels
    )

    def init(self, context):
        self.outputs.new('TGR_SKT_Layout', "Layout")
        self.inputs.new('TGR_SKT_Layout', "Item 001")

    def draw_buttons(self, context, layout):
        layout.prop(self, "columns")
        layout.prop(self, "even_columns", toggle=True)
        layout.prop(self, "align", toggle=True)


class TGR_LY_ND_Empty(Node):
    bl_idname = "TGR_LY_ND_Empty"
    bl_label = "Empty"
    bl_icon = 'ALIGN_JUSTIFY'

    def init(self, context):
        self.outputs.new('TGR_SKT_Layout', "Layout")


_PANEL_ENUM_CACHE: list[tuple[str, str, str]] = []


class TGR_LY_ND_Panel(BaseDynamicLayoutNode):
    bl_idname = "TGR_LY_ND_Panel"
    bl_label = "Panel"
    bl_icon = 'ALIGN_JUSTIFY'

    def _get_panel_enum_items(self, context):
        """Dynamically generate enum items based on the panels available in the current UI tree"""
        global _PANEL_ENUM_CACHE
        items = [("NONE", "None", "No parent panel")]
        if self.id_data:
            for node in self.id_data.nodes:
                if isinstance(node, TGR_LY_ND_Panel) and node != self:
                    items.append((node.name, node.panel_name.strip(), ""))
        _PANEL_ENUM_CACHE = items
        return _PANEL_ENUM_CACHE

    panel_name: StringProperty(name="Panel Name", default="",
                         description="Name of the panel", update=compile_panels)
    parent: EnumProperty(name="Parent Panel", items=_get_panel_enum_items,
                         description="Parent panel for nesting (optional)", update=compile_panels)
    index: IntProperty(name="Position Index", default=0, update=compile_panels)
    
    @property
    def parent_node(self) -> Node | None:
        if self.parent and self.parent != "NONE" and self.id_data:
            node = self.id_data.nodes.get(self.parent)
            if node and node.bl_idname == "TGR_LY_ND_Panel" and node != self:
                return node
        return None
    
    @property
    def script_parent_id(self) -> str:
        return self.parent_node.script_class_name if self.parent_node else ""
    
    @property
    def script_class_name(self) -> str:
        clean_current_name = clean_name(self.panel_name.strip())
        if self.parent_node:
            clean_parent_name = clean_name(self.parent_node.panel_name.strip())
            return f"TGR_PT_{clean_parent_name}_{clean_current_name}"[:63]
        return f"TGR_PT_{clean_current_name}"[:63]

    def init(self, context):
        self.inputs.new('TGR_SKT_Layout', "Item 01")

    def draw_buttons(self, context, layout):
        layout.prop(self, "panel_name", text="", placeholder="Panel Name")
        layout.prop(self, "parent", text="Parent Panel")
        layout.prop(self, "index", text="Position Index")


class TGR_LY_ND_Separator(Node):
    bl_idname = "TGR_LY_ND_Separator"
    bl_label = "Separator"
    bl_icon = 'ALIGN_JUSTIFY'

    def init(self, context):
        self.outputs.new('TGR_SKT_Layout', "Layout")


class TGR_LY_ND_Prop(Node):
    bl_idname = "TGR_LY_ND_Prop"
    bl_label = "Layout Prop"
    bl_icon = 'ALIGN_JUSTIFY'

    def _input_exists(self, option: str) -> bool:
        return any(input_socket.name == option for input_socket in self.inputs[2:])

    def _clean_inputs(self) -> None:
        to_remove = [socket.name for socket in self.inputs[2:]]
        for input_name in to_remove:
            self.inputs.remove(self.inputs[input_name])

    def _update_inputs(self, node: Node):

        if node is None:
            self._clean_inputs()
            return

        input_options = {
            "FLOAT": {"Slider": "NodeSocketBool"},
            "INT": {"Slider": "NodeSocketBool"},
            "BOOL": {"Toggle": "NodeSocketBool", "Invert Checkbox": "NodeSocketBool"},
            "STR": {"Placeholder": "NodeSocketString"},
            "FLOAT_ARRAY": {"Slider": "NodeSocketBool"},
            "INT_ARRAY": {"Slider": "NodeSocketBool"},
            "BOOL_ARRAY": {"Toggle": "NodeSocketBool", "Invert Checkbox": "NodeSocketBool"},
            "TGR_PF_ND_Float": {"Slider": "NodeSocketBool"},
            "TGR_PF_ND_Vector": {"Slider": "NodeSocketBool"},
            "TGR_PF_ND_Color": {},
            "TGR_PF_ND_Int": {"Slider": "NodeSocketBool"},
            "TGR_PF_ND_Bool": {"Toggle": "NodeSocketBool", "Invert Checkbox": "NodeSocketBool"},
            "TGR_PF_ND_String": {"Placeholder": "NodeSocketString"},
            "TGR_PF_ND_Object": {"Placeholder": "NodeSocketString"},
            "TGR_PF_ND_Enum": {},
        }

        option_key: str | None = None
        if node.bl_idname == "TGR_LY_ND_CustomProp":
            option_key = node.prop_type
        else:
            option_key = node.bl_idname

        if not input_options.get(option_key):
            self._clean_inputs()
            return

        for option, node_type in input_options[option_key].items():
            if self._input_exists(option):
                continue
            self.inputs.new(node_type, option)

        for input_socket in self.inputs[2:]:
            if input_socket.name not in input_options[option_key]:
                self.inputs.remove(input_socket)

    def update(self):
        prop_input = self.inputs.get("Prop")
        prop_res = resolve_input_source(prop_input)
        if not prop_res or prop_res[0].bl_idname != "TGR_SKT_Property":
            for input_socket in self.inputs[2:]:
                self.inputs.remove(input_socket)
            return

        source_node = None
        if prop_input.links[0].from_node.bl_idname == "TGR_LY_ND_CustomProp":
            source_node = prop_input.links[0].from_node
        elif prop_input.links[0].from_node.bl_idname == "TGR_PF_ND_Get_Property":
            source_node = prop_input.links[0].from_node.current_node

        if source_node:
            self._update_inputs(source_node)

    def init(self, context):
        self.inputs.new('TGR_SKT_Property', "Prop")
        self.inputs.new('NodeSocketString', "Text")
        self.outputs.new('TGR_SKT_Layout', "Layout")


def update_custom_prop(self, context):
    for link in self.outputs[0].links:
        if link.to_node.bl_idname == "TGR_LY_ND_Prop":
            link.to_node.update()

    compile_panels(self, context)


class TGR_LY_ND_CustomProp(Node):
    bl_idname = "TGR_LY_ND_CustomProp"
    bl_label = "Custom Property"
    bl_icon = 'ALIGN_JUSTIFY'

    def _get_custom_property_enum_items(self, context):
        """Dynamically generate enum items based on the custom properties available in the target object"""
        items = []
        target = self.target
        if self.target:
            if self.target.type == 'ARMATURE' and self.subtarget:
                target = self.target.pose.bones[self.subtarget]
                for prop_name in target.keys():
                    if not prop_name.startswith("_"):
                        items.append((prop_name, prop_name, ""))
            else:
                for prop_name in target.keys():
                    if not prop_name.startswith("_"):
                        items.append((prop_name, prop_name, ""))

        return items

    target: PointerProperty(name="Target Object", type=bpy.types.Object,
                            description="Object that contains the custom property", update=update_custom_prop)
    subtarget: StringProperty(
        name="Bone", default="", description="Name of the bone that contains the custom property (optional)", update=update_custom_prop)
    property_name: EnumProperty(name="Custom Property", items=_get_custom_property_enum_items,
                                description="Custom property to display in the UI", update=update_custom_prop)

    def _get_prop(self):
        if not self.target:
            return

        if self.target.type != 'ARMATURE' or (self.target.type == 'ARMATURE' and not self.subtarget):
            return self.target.get(self.property_name)
        bone = self.target.pose.bones.get(self.subtarget)
        return bone.get(self.property_name) if bone else None

    @property
    def prop_type(self) -> str | None:
        prop = self._get_prop()

        if isinstance(prop, IDPropertyArray):
            if prop.typecode in {"f", "d"}:
                return 'FLOAT_ARRAY'
            if prop.typecode == "i":
                return 'INT_ARRAY'
            if prop.typecode == "b":
                return 'BOOL_ARRAY'

        if isinstance(prop, float):
            return 'FLOAT'
        if isinstance(prop, bool):
            return 'BOOL'
        if isinstance(prop, int):
            return 'INT'
        if isinstance(prop, str):
            return 'STR'

        return None

    def init(self, context):
        self.outputs.new('TGR_SKT_Property', "Prop")
        self.outputs.new('NodeSocketString', "Name")

    def draw_buttons(self, context, layout):
        layout.prop(self, "target", text="", placeholder="Target Object")
        if self.target and self.target.type == 'ARMATURE':
            layout.prop_search(self, "subtarget", self.target.data,
                               "bones", text="", icon='BONE_DATA')
        layout.prop(self, "property_name", text="",
                    placeholder="Property Name")


class TGR_LY_ND_Label(Node):
    bl_idname = "TGR_LY_ND_Label"
    bl_label = "Label"
    bl_icon = 'ALIGN_JUSTIFY'

    use_icon: BoolProperty(
        name="Use Icon",
        default=False,
        update=compile_panels
    )
    icon: EnumProperty(
        name="Icon",
        description="Select an icon to be used",
        items=tuple(BLENDER_ICONS),
        update=compile_panels
    )

    def init(self, context):
        self.inputs.new('NodeSocketString', "Text")
        self.outputs.new('TGR_SKT_Layout', "Layout")

    def draw_buttons(self, context, layout):
        layout.prop(self, "use_icon", toggle=True)
        if self.use_icon:
            layout.template_icon_view(self, "icon", scale=2.0, scale_popup=2.0)


class TGR_LY_ND_BoneCollection(Node):
    bl_idname = "TGR_LY_ND_BoneCollection"
    bl_label = "Bone Collection"
    bl_icon = 'ALIGN_JUSTIFY'

    use_visibility: BoolProperty(
        name="Use Visibility", default=True, update=compile_panels)
    use_solo: BoolProperty(
        name="Use Solo", default=False, update=compile_panels)
    use_alias: BoolProperty(
        name="Use Alias", default=False, update=compile_panels)
    alias: StringProperty(name="Alias", default="",
                          description="Alias for the bone collection", update=compile_panels)

    def _get_bone_collection_items(self, context):
        """Dynamically generate enum items based on the bone collections available in the armature"""
        items = []
        obj = context.object
        if obj and obj.type == 'ARMATURE':
            for collection in obj.data.collections_all:
                items.append((collection.name, collection.name, ""))
        return items

    collection_name: EnumProperty(
        name="Bone Collection", items=_get_bone_collection_items, update=compile_panels)

    def init(self, context):
        self.outputs.new('TGR_SKT_Layout', "Layout")
        self.outputs.new('NodeSocketBool', "Is Visible")
        self.outputs.new('NodeSocketBool', "Is Solo")

    def draw_buttons(self, context, layout):
        layout.prop(self, "collection_name", text="")
        layout.prop(self, "use_alias", text="Use Alias", toggle=True)
        if self.use_alias:
            layout.prop(self, "alias", text="", placeholder="Alias")
        row = layout.row(align=True)
        row.prop(self, "use_visibility", text="Use Visibility", toggle=True)
        row.prop(self, "use_solo", text="Use Solo", toggle=True)


class TGR_LY_ND_Operator(Node):
    bl_idname = "TGR_LY_ND_Operator"
    bl_label = "Layout Operator"
    bl_icon = "ALIGN_JUSTIFY"
    
    use_icon: BoolProperty(
        name="Use Icon",
        default=False,
        update=compile_panels,
    )
    icon: EnumProperty(
        name="Icon",
        description="Select an icon for the operator button",
        items=tuple(BLENDER_ICONS),
        update=compile_panels,
    )
    
    def init(self, context):
        self.inputs.new("TGR_SKT_Executable", "Operator")
        text_socket = self.inputs.new("NodeSocketString", "Text")
        text_socket.default_value = ""
        depress_socket = self.inputs.new("NodeSocketBool", "Depress")
        depress_socket.default_value = False
        emboss_socket = self.inputs.new("NodeSocketBool", "Emboss")
        emboss_socket.default_value = True
        
        self.outputs.new("TGR_SKT_Layout", "Layout")
    
    def draw_buttons(self, context, layout):
        layout.prop(self, "use_icon", toggle=True)
        if self.use_icon:
            layout.template_icon_view(self, "icon", scale=2.0, scale_popup=2.0)

# =========================================================
# Flow Control Nodes
# =========================================================


class TGR_FC_ND_If(Node):
    bl_idname = "TGR_FC_ND_If"
    bl_label = "If"
    bl_icon = 'ALIGN_JUSTIFY'

    default_condition: BoolProperty(name="Default Condition",
                                    default=True,
                                    description="Default condition for the If node when no input is connected",
                                    update=compile_panels)

    def init(self, context):
        self.inputs.new('NodeSocketBool', "Condition")
        self.inputs.new('TGR_SKT_Any', "True")
        self.inputs.new('TGR_SKT_Any', "False")

        self.outputs.new('TGR_SKT_Any', "Result")


class TGR_FC_ND_And(Node):
    bl_idname = "TGR_FC_ND_And"
    bl_label = "And"
    bl_icon = 'ALIGN_JUSTIFY'

    def init(self, context):
        self.inputs.new('NodeSocketBool', "A")
        self.inputs.new('NodeSocketBool', "B")
        self.outputs.new('NodeSocketBool', "Result")


class TGR_FC_ND_Or(Node):
    bl_idname = "TGR_FC_ND_Or"
    bl_label = "Or"
    bl_icon = 'ALIGN_JUSTIFY'

    def init(self, context):
        self.inputs.new('NodeSocketBool', "A")
        self.inputs.new('NodeSocketBool', "B")
        self.outputs.new('NodeSocketBool', "Result")


class TGR_FC_ND_Not(Node):
    bl_idname = "TGR_FC_ND_Not"
    bl_label = "Not"
    bl_icon = 'ALIGN_JUSTIFY'

    def init(self, context):
        self.inputs.new('NodeSocketBool', "A")
        self.outputs.new('NodeSocketBool', "Result")


class TGR_FC_ND_Compare(Node):
    bl_idname = "TGR_FC_ND_Compare"
    bl_label = "Compare"
    bl_icon = 'ALIGN_JUSTIFY'

    operation: EnumProperty(
        name="Operation",
        items=[
            ('EQUAL', "Equal", ""),
            ('NOT_EQUAL', "Not Equal", ""),
            ('LESS', "Less Than", ""),
            ('GREATER', "Greater Than", ""),
            ('LESS_EQUAL', "Less or Equal", ""),
            ('GREATER_EQUAL', "Greater or Equal", ""),
            ('EXPRESSION', "Python Expression", ""),
        ],
        default='EQUAL',
        update=compile_panels
    )
    expression: StringProperty(
        name="Expression",
        default="A == B",
        description="Python Expression using A and B as variables",
        update=compile_panels
    )

    def init(self, context):
        self.inputs.new('TGR_SKT_Any', 'A')
        self.inputs.new('TGR_SKT_Any', 'B')
        self.outputs.new('NodeSocketBool', 'Condition')

    def draw_buttons(self, context, layout):
        layout.prop(self, "operation", text="", placeholder="Operation")
        if self.operation == 'EXPRESSION':
            layout.prop(self, "expression", text="", placeholder="Expression")
