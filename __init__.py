import bpy
import nodeitems_utils
from nodeitems_utils import NodeCategory, NodeItem, NodeItemCustom

from . import properties, operators, ui, node_tree_compilation
from .properties import TGR_Properties, TGR_Collection_Properties

# ----- PREFERENCES -----
from .tgr_preferences import TGR_Preferences


class TGR_NodeCategory(NodeCategory):
    @classmethod
    def poll(cls, context):
        return context.space_data.tree_type == 'TGR_NT_UI'

def tgr_node_separator(self, layout, context):
    layout.separator()

node_categories = [
    
    TGR_NodeCategory("LAYOUT", "Layout", items=[
        NodeItem("TGR_LY_ND_Panel"),
        NodeItemCustom(draw=tgr_node_separator),
        NodeItem("TGR_LY_ND_Label"),
        NodeItem("TGR_LY_ND_Prop"),
        NodeItem("TGR_LY_ND_Operator"),
        NodeItem("TGR_LY_ND_BoneCollection"),
        NodeItemCustom(draw=tgr_node_separator),
        NodeItem("TGR_LY_ND_Row"),
        NodeItem("TGR_LY_ND_Column"),
        NodeItem("TGR_LY_ND_Box"),
        NodeItem("TGR_LY_ND_Grid"),
        NodeItem("TGR_LY_ND_Split"),
        NodeItemCustom(draw=tgr_node_separator),
        NodeItem("TGR_LY_ND_Empty"),
        NodeItem("TGR_LY_ND_Separator"),
    ]),

    TGR_NodeCategory("PROPERTY", "Property", items=[
        NodeItem("TGR_PP_ND_PropertyGroup"),
        NodeItem("TGR_PF_ND_Get_Property"),
        NodeItem("TGR_LY_ND_CustomProp"),
        NodeItemCustom(draw=tgr_node_separator),
        NodeItem("TGR_PF_ND_Float"),
        NodeItem("TGR_PF_ND_Int"),
        NodeItem("TGR_PF_ND_String"),
        NodeItem("TGR_PF_ND_Bool"),
        NodeItem("TGR_PF_ND_Vector"),
        NodeItem("TGR_PF_ND_Color"),
        NodeItemCustom(draw=tgr_node_separator),
        NodeItem("TGR_PF_ND_Enum"),
        NodeItem("TGR_PF_ND_EnumItem"),
        NodeItemCustom(draw=tgr_node_separator),
        NodeItem("TGR_PF_ND_Object"),
    ]),

    TGR_NodeCategory("VALUE", "Value", items=[
        NodeItem("TGR_VL_ND_Float"),
        NodeItem("TGR_VL_ND_Int"),
        NodeItem("TGR_VL_ND_String"),
        NodeItem("TGR_VL_ND_Bool"),
        NodeItem("TGR_VL_ND_Float_Vector"),
        NodeItem("TGR_VL_ND_Int_Vector"),
        NodeItem("TGR_VL_ND_Color"),
    ]),

    TGR_NodeCategory("EXECUTABLE", "Executable", items=[
        NodeItem("TGR_EX_ND_Operator"),
        NodeItem("TGR_EX_ND_Callback"),
    ]),

    TGR_NodeCategory("FLOW_CONTROL", "Flow Control", items=[
        NodeItem("TGR_FC_ND_If"),
        NodeItem("TGR_FC_ND_And"),
        NodeItem("TGR_FC_ND_Or"),
        NodeItem("TGR_FC_ND_Not"),
        NodeItem("TGR_FC_ND_Compare"),
    ]),
]    

# Keymaps reference
keymaps = []

# Object Mode Add menu appendix
def object_add_draw_menu(self, context):
    layout = self.layout
    layout.separator()
    layout.operator("tgr.add_tgr_armature", text="TGR Armature", icon="OUTLINER_OB_ARMATURE")

# Node Tree Header draw appendix
def header_draw_menu(self, context):
    layout = self.layout
    layout.separator()
    layout.operator("tgr.generate_ui", text="Generate UI", icon="PLAY")

def register():

    # Register classes
    bpy.utils.register_class(TGR_Preferences)
    properties.register()
    operators.register()
    ui.register()
        
    # Register node categories
    nodeitems_utils.register_node_categories("TGR_NODE_CATEGORIES", node_categories)

    # Add properties to the armature object
    bpy.types.Object.tgr_props = bpy.props.PointerProperty(type=TGR_Properties)
    bpy.types.Object.tgr_collections = bpy.props.PointerProperty(type=TGR_Collection_Properties)
    # bpy.types.Object.tgr_rig_ui_props = bpy.props.PointerProperty(type=TGR_RIG_UI_Properties)

    wm = bpy.context.window_manager
    # Add new Keymap
    km = wm.keyconfigs.addon.keymaps.new(name='Armature', space_type='EMPTY')
    # Add new Keymap items to call the TGR_MT_EditMode_PieMenu pie menu
    kmi = km.keymap_items.new('wm.call_menu_pie', 'D', 'PRESS')
    kmi.properties.name = 'TGR_MT_EditMode_PieMenu'
    kmi.active = True
    keymaps.append((km, kmi))

    # Add new Keymap
    km = wm.keyconfigs.addon.keymaps.new(name='Pose', space_type='EMPTY')
    # Add new Keymap items to call the TGR_MT_PoseMode_Constraints_PieMenu pie menu
    kmi = km.keymap_items.new('wm.call_menu_pie', 'D', 'PRESS')
    kmi.properties.name = 'TGR_MT_PoseMode_Constraints_PieMenu'
    kmi.active = True
    keymaps.append((km, kmi))

    # Add new Keymap
    km = wm.keyconfigs.addon.keymaps.new(name='Weight Paint', space_type='EMPTY')
    # Add new Keymap items to call the TGR_MT_WP_PieMenu pie menu
    kmi = km.keymap_items.new('wm.call_menu_pie', 'D', 'PRESS')
    kmi.properties.name = 'TGR_MT_WP_PieMenu'
    kmi.active = True
    keymaps.append((km, kmi))

    # Add new Keymap
    km = wm.keyconfigs.addon.keymaps.new(name='Weight Paint', space_type='EMPTY')
    # Add new Keymap items to call the TGR_MT_WP_Extras_PieMenu pie menu
    kmi = km.keymap_items.new('wm.call_menu_pie', 'X', 'PRESS')
    kmi.properties.name = 'TGR_MT_WP_Extras_PieMenu'
    kmi.active = True
    keymaps.append((km, kmi))

    # Add new Keymap
    km = wm.keyconfigs.addon.keymaps.new(name='Armature', space_type='EMPTY')
    # Add new Keymap items to call the TGR_MT_EditMode_AddBone pie menu
    kmi = km.keymap_items.new('wm.call_menu', 'A', 'PRESS', shift=True)
    kmi.properties.name = 'TGR_MT_EditMode_AddBone'
    kmi.active = True
    keymaps.append((km, kmi))

    # Add new Keymap
    km = wm.keyconfigs.addon.keymaps.new(name='Pose', space_type='EMPTY')
    # Add new Keymap items to call the TGR_OT_SelectBonesByName operator
    kmi = km.keymap_items.new('tgr.select_bones_by_name', 'F', 'PRESS', ctrl=True)
    kmi.active = True
    keymaps.append((km, kmi))

    # Add new Keymap
    km = wm.keyconfigs.addon.keymaps.new(name='Armature', space_type='EMPTY')
    # Add new Keymap items to call the TGR_OT_SelectBonesByName operator
    kmi = km.keymap_items.new('tgr.select_bones_by_name', 'F', 'PRESS', ctrl=True)
    kmi.active = True
    keymaps.append((km, kmi))

    # Append the Add TGR rig to the add menu
    bpy.types.VIEW3D_MT_add.append(object_add_draw_menu)
    # Append the Generate UI button to the node editor header
    # bpy.types.NODE_HT_header.append(header_draw_menu)

def unregister():
    # Unregister node categories
    nodeitems_utils.unregister_node_categories("TGR_NODE_CATEGORIES")
    # Remove the Add TGR rig from the add menu
    bpy.types.VIEW3D_MT_add.remove(object_add_draw_menu)
    # Remove the Generate UI button from the node editor header
    # bpy.types.NODE_HT_header.remove(header_draw_menu)

    # Clear keymaps
    for km, kmi in keymaps:
        km.keymap_items.remove(kmi)
    keymaps.clear()

    # Remove properties from the armature object
    del bpy.types.Object.tgr_collections
    del bpy.types.Object.tgr_props
    
    ui.unregister()
    operators.unregister()
    properties.unregister()
    bpy.utils.unregister_class(TGR_Preferences)

if __name__ == "__main__":
    register()
