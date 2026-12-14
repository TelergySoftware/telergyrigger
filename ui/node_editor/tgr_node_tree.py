import bpy
from bpy.types import NodeTree
from ...node_tree_compilation import run_tgr_ui_generator, get_tree_state

_TREE_TOPOLOGY_CACHE: dict[int, dict[str, tuple]] = {}

# Define which output socket types are allowed to plug into which input socket types
ALLOWED_SOCKET_CONVERSIONS: dict[str, set[str]] = {
    # Strict structural sockets (1-to-1 match only)
    "TGR_SKT_Layout": {"TGR_SKT_Layout"},
    "TGR_SKT_Executable": {"TGR_SKT_Executable"},
    "TGR_SKT_EnumItem": {"TGR_SKT_EnumItem"},

    # Property sockets accept TGR_SKT_Property
    "TGR_SKT_Property": {
        "TGR_SKT_Property",
    },

    # Wildcard socket (Compare A/B, If True/False)
    "TGR_SKT_Any": {
        "TGR_SKT_Any",
        "TGR_SKT_Layout",
        "TGR_SKT_Property",
        "TGR_SKT_Enum",
        "NodeSocketFloat",
        "NodeSocketInt",
        "NodeSocketString",
        "NodeSocketBool",
        "NodeSocketVector",
        "NodeSocketColor",
        "NodeSocketObject",
    },

    # Implicit value conversions (like Blender's native nodes)
    "NodeSocketFloat": {"NodeSocketFloat", "NodeSocketInt", "NodeSocketBool"},
    "NodeSocketInt": {"NodeSocketInt", "NodeSocketFloat", "NodeSocketBool"},
    "NodeSocketBool": {"NodeSocketBool", "NodeSocketInt", "NodeSocketFloat"},
    "NodeSocketVector": {"NodeSocketVector", "NodeSocketColor", "NodeSocketFloat"},
    "NodeSocketColor": {"NodeSocketColor", "NodeSocketVector"},
    "NodeSocketString": {
        "NodeSocketString",
        "NodeSocketFloat",
        "NodeSocketInt",
        "NodeSocketBool",
    },
    "NodeSocketObject": {"NodeSocketObject"},
}

def is_socket_link_compatible(from_socket, to_socket) -> bool:
    src = from_socket.bl_idname
    dst = to_socket.bl_idname

    if src == dst:
        return True

    # TGR_LY_ND_Prop's 'Prop' socket should ONLY accept TGR_SKT_Property (Get Property / Custom Prop),
    # whereas TGR_PP_ND_PropertyGroup's 'Property XX' sockets accept TGR_PF_ND_* outputs.
    if dst == "TGR_SKT_Property" and to_socket.node.bl_idname == "TGR_LY_ND_Prop":
        return src == "TGR_SKT_Property"

    return src in ALLOWED_SOCKET_CONVERSIONS.get(dst, set())

class TGR_NT_UI(NodeTree):
    bl_idname = "TGR_NT_UI"
    bl_label = "TGR UI Editor"
    bl_icon = "NODETREE"

    armature: bpy.props.PointerProperty(
        name="Armature",
        type=bpy.types.Object,
        poll=lambda self, obj: obj.type == 'ARMATURE',
    )
    
    # Define the node tree's sockets
    @classmethod
    def poll(cls, context):
        return context.object is not None and context.object.type == 'ARMATURE'

    def update(self):
        """Triggers every time a node is moved, added, connected, or edited."""
        self._validate_links()
        
        tree_ptr = self.as_pointer()
        prev_cache = _TREE_TOPOLOGY_CACHE.setdefault(tree_ptr, {})
        tree_state = get_tree_state(self)
        
        pg_nodes = tuple(
            node.name for node in self.nodes if node.bl_idname == "TGR_PP_ND_PropertyGroup"
        )
        
        pg_links = tuple(
            (link.from_node.name, link.from_socket.identifier,
             link.to_node.name, link.to_socket.identifier)
            for link in self.links
            if link.is_valid and (
                link.to_node.bl_idname == "TGR_PP_ND_PropertyGroup"
                or link.to_node.bl_idname.startswith("TGR_PF_ND_")
            )
        )
        
        pg_signals = (pg_nodes, pg_links)
        
        panel_nodes = tuple(
            node.name for node in self.nodes if node.bl_idname == "TGR_LY_ND_Panel"
        )
                
        panel_links = tuple(
            (link.from_node.name, link.from_socket.identifier,
                link.to_node.name, link.to_socket.identifier)
            for link in self.links
            if link.is_valid and
                link.to_node.bl_idname != "TGR_PP_ND_PropertyGroup"
                and not link.to_node.bl_idname.startswith("TGR_PF_ND_")
        )
        
        panel_socket_defaults = tuple(
            (
                node.name,
                socket.identifier,
                tuple(socket.default_value)
                if hasattr(socket.default_value, "__len__") and not isinstance(socket.default_value, str)
                else socket.default_value
            )
            for node in self.nodes
            if node.bl_idname != "TGR_PP_ND_PropertyGroup" and not node.bl_idname.startswith("TGR_PF_ND_")
            for socket in node.inputs
            if not socket.is_linked and hasattr(socket, "default_value")
        )
        
        panel_signals = (panel_nodes, panel_links, panel_socket_defaults)
        
        changed = False
        if pg_signals != prev_cache.get("pg"):
            prev_cache["pg"] = pg_signals
            tree_state.set_dirty_sections("property_groups", "panels", "callbacks")
            changed = True
        
        if panel_signals != prev_cache.get("panels"):
            prev_cache["panels"] = panel_signals
            tree_state.set_dirty_sections("panels")
            changed = True

        if changed:
            run_tgr_ui_generator(self)

    def _validate_links(self):
        for link in list(self.links):
            compatible = is_socket_link_compatible(link.from_socket, link.to_socket)
            
            if link.is_valid != compatible:
                link.is_valid = compatible