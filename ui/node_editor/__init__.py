import bpy
# Core node system components
from .tgr_node_tree import TGR_NT_UI
from .tgr_socket import (
    TGR_SKT_EnumItem,
    TGR_SKT_Enum,
    TGR_SKT_Property,
    TGR_SKT_Executable,
    TGR_SKT_Layout,
    TGR_SKT_SplitItem,
    TGR_SKT_Any,
)

# Node classes
from .tgr_nodes import (
    # Output nodes
    
    
    # UI layout nodes
    TGR_LY_ND_Empty,
    TGR_LY_ND_Row,
    TGR_LY_ND_Column,
    TGR_LY_ND_Box,
    TGR_LY_ND_Split,
    TGR_LY_ND_Grid,
    TGR_LY_ND_Panel,
    TGR_LY_ND_Separator,
    TGR_LY_ND_BoneCollection,
    TGR_LY_ND_Prop,
    TGR_LY_ND_CustomProp,
    TGR_LY_ND_Label,
    TGR_LY_ND_Operator,
    # Value Nodes
    TGR_VL_ND_Float,
    TGR_VL_ND_Int,
    TGR_VL_ND_String,
    TGR_VL_ND_Bool,
    TGR_VL_ND_Float_Vector,
    TGR_VL_ND_Int_Vector,
    TGR_VL_ND_Color,
    # Property Field Nodes
    TGR_PF_ND_Get_Property,
    TGR_PF_ND_Float,
    TGR_PF_ND_Int,
    TGR_PF_ND_Bool,
    TGR_PF_ND_String,
    TGR_PF_ND_Vector,
    TGR_PF_ND_Color,
    TGR_PF_ND_Object,
    TGR_PF_ND_Enum,
    TGR_PF_ND_EnumItem,
    TGR_PP_ND_PropertyGroup,
    # Executable nodes
    TGR_EX_ND_Operator,
    TGR_EX_ND_Callback,
    # Flow control nodes
    TGR_FC_ND_If,
    TGR_FC_ND_And,
    TGR_FC_ND_Or,
    TGR_FC_ND_Not,
    TGR_FC_ND_Compare,
)


NODE_CLASSES = [
    # Core node system components
    TGR_NT_UI,
    # Socket classes
    TGR_SKT_EnumItem,
    TGR_SKT_Enum,
    TGR_SKT_Property,
    TGR_SKT_Executable,
    TGR_SKT_Layout,
    TGR_SKT_SplitItem,
    TGR_SKT_Any,
    # Layout nodes
    TGR_LY_ND_Empty,
    TGR_LY_ND_Row,
    TGR_LY_ND_Column,
    TGR_LY_ND_Box,
    TGR_LY_ND_Split,
    TGR_LY_ND_Grid,
    TGR_LY_ND_Panel,
    TGR_LY_ND_Separator,
    TGR_LY_ND_BoneCollection,
    TGR_LY_ND_Prop,
    TGR_LY_ND_CustomProp,
    TGR_LY_ND_Label,
    TGR_LY_ND_Operator,
    # Value Nodes
    TGR_VL_ND_Float,
    TGR_VL_ND_Int,
    TGR_VL_ND_String,
    TGR_VL_ND_Bool,
    TGR_VL_ND_Float_Vector,
    TGR_VL_ND_Int_Vector,
    TGR_VL_ND_Color,
    # Property Field nodes
    TGR_PF_ND_Get_Property,
    TGR_PF_ND_Float,
    TGR_PF_ND_Int,
    TGR_PF_ND_Bool,
    TGR_PF_ND_String,
    TGR_PF_ND_Vector,
    TGR_PF_ND_Color,
    TGR_PF_ND_Object,
    TGR_PF_ND_Enum,
    TGR_PF_ND_EnumItem,
    TGR_PP_ND_PropertyGroup,
    # Operator nodes
    TGR_EX_ND_Operator,
    TGR_EX_ND_Callback,
    # Flow control nodes
    TGR_FC_ND_If,
    TGR_FC_ND_And,
    TGR_FC_ND_Or,
    TGR_FC_ND_Not,
    TGR_FC_ND_Compare,
]


def register():
    for cls in NODE_CLASSES:
        bpy.utils.register_class(cls)

def unregister():
    for cls in reversed(NODE_CLASSES):
        bpy.utils.unregister_class(cls)
