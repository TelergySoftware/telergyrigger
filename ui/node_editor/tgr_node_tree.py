import bpy
from bpy.types import NodeTree, NodeSocket
from ...node_tree_compilation import run_tgr_ui_generator, get_tree_state


# =========================================================================
# Module Variables
# =========================================================================
_TREE_TOPOLOGY_CACHE: dict[int, dict[str, tuple]] = {}
_PENDING_VALIDATION_TREES: set[str] = set()

PROPERTY_DEFINITION_NODES = {
    "TGR_PF_ND_Bool",
    "TGR_PF_ND_Color",
    "TGR_PF_ND_Enum",
    "TGR_PF_ND_Float",
    "TGR_PF_ND_Int",
    "TGR_PF_ND_Object",
    "TGR_PF_ND_String",
    "TGR_PF_ND_Vector",
}

PROPERTY_REFERENCE_NODES = {
    "TGR_PF_ND_Get_Property",
    "TGR_LY_ND_CustomProp",
}

# Define which output socket types are allowed to plug into which input socket types
ALLOWED_SOCKET_CONVERSIONS: dict[str, set[str]] = {
    # Strict structural sockets (1-to-1 match only)
    "TGR_SKT_Layout": {"TGR_SKT_Layout", "TGR_SKT_Any"},
    "TGR_SKT_Executable": {"TGR_SKT_Executable"},
    "TGR_SKT_EnumItem": {"TGR_SKT_EnumItem"},
    "TGR_SKT_Property": {"TGR_SKT_Property"},

    # Wildcard socket (Compare A/B, If True/False)
    "TGR_SKT_Any": {
        "TGR_SKT_Any",
        "TGR_SKT_Layout",
        "TGR_SKT_Property",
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
        "TGR_SKT_Property",
    },
    "NodeSocketObject": {"NodeSocketObject"},
}

# =========================================================================
# Validation Functions
# =========================================================================
def _resolve_upstream_origin(socket: NodeSocket) -> NodeSocket:
    """Walks backward throug NodeReroute chains to find the real source socket"""
    visited = set()
    current_socket = socket
    while current_socket is not None and current_socket.node.bl_idname == "NodeReroute":
        ptr = current_socket.node.as_pointer()
        if ptr in visited:
            return None
        visited.add(ptr)
        in_socket = current_socket.node.inputs[0] if current_socket.node.inputs else None
        if not in_socket or not in_socket.is_linked:
            return current_socket  # Unconnected reroute is valid
        current_socket = in_socket.links[0].from_socket
    return current_socket


def is_socket_link_compatible(from_socket: NodeSocket, to_socket: NodeSocket) -> bool:
    """Safely checks socket and semantic compatibility without holding RNA references"""
    if from_socket is None or to_socket is None:
        return False
    
    from_node = getattr(from_socket, "node", None)
    to_node = getattr(to_socket, "node", None)
    
    if from_node is None or to_node is None:
        return False
    
    if to_node.bl_idname == "NodeReroute":
        return True
    
    origin_socket = _resolve_upstream_origin(from_socket)
    if origin_socket is None:
        return False  # Cyclic reroute loop
    
    origin_node = origin_socket.node
    if origin_node.bl_idname == "NodeReroute":
        return True
    
    src = origin_socket.bl_idname
    dst = to_socket.bl_idname
    
    if dst == "TGR_SKT_Property":
        if src != "TGR_SKT_Property":
            return False
        if to_node.bl_idname == "TGR_PP_ND_PropertyGroup":
            return origin_node.bl_idname in PROPERTY_DEFINITION_NODES
        if to_node.bl_idname == "TGR_LY_ND_Prop":
            return origin_node.bl_idname in PROPERTY_REFERENCE_NODES
        return True
    
    # Only property fields are allowed
    if src == "TGR_SKT_Property" and origin_node.bl_idname not in PROPERTY_REFERENCE_NODES:
        return False
    
    if dst == "TGR_SKT_Executable":
        if src != "TGR_SKT_Executable":
            return False
        if to_node.bl_idname == "TGR_LY_ND_Operator":
            return origin_node.bl_idname == "TGR_EX_ND_Operator"
        if to_node.bl_idname in PROPERTY_DEFINITION_NODES:
            return origin_node.bl_idname == "TGR_EX_ND_Callback"
        return True
    
    if src not in ALLOWED_SOCKET_CONVERSIONS.get(dst, {dst}):
        return False

    return True


def _run_deferred_link_validation() -> None:
    """Runs on the main thread right after the C++ tree update"""
    tree_names = list(_PENDING_VALIDATION_TREES)
    _PENDING_VALIDATION_TREES.clear()
    
    needs_redraw = False
    
    for name in tree_names:
        tree = bpy.data.node_groups.get(name)
        if tree is None or tree.bl_idname != "TGR_NT_UI":
            continue
        
        for node in tree.nodes:
            if node.bl_idname != "NodeReroute":
                continue
            
            in_socket = node.inputs[0] if node.inputs else None
            if in_socket and in_socket.is_linked:
                origin_socket = _resolve_upstream_origin(in_socket.links[0].from_socket)
                if origin_socket and origin_socket.node.bl_idname != "NodeReroute":
                    target_idname = origin_socket.bl_idname
                    if node.socket_idname != target_idname:
                        node.socket_idname = target_idname
                        needs_redraw = True
        
        for link in tree.links:
            compatible = is_socket_link_compatible(link.from_socket, link.to_socket)
            
            if link.is_valid != compatible:
                link.is_valid = compatible
                needs_redraw = True
    
    if needs_redraw and bpy.context.window_manager:
        for window in bpy.context.window_manager.windows:
            if window.screen:
                for area in window.screen.areas:
                    if area.type == 'NODE_EDITOR':
                        area.tag_redraw()
    
    return None


def schedule_link_validation(tree: NodeTree) -> None:
    if tree is None:
        return
    
    _PENDING_VALIDATION_TREES.add(tree.name)
    if not bpy.app.timers.is_registered(_run_deferred_link_validation):
        bpy.app.timers.register(_run_deferred_link_validation, first_interval=0.0)

# =========================================================================
# Node Tree
# =========================================================================
class TGR_NT_UI(NodeTree):
    bl_idname = "TGR_NT_UI"
    bl_label = "TGR UI Editor"
    bl_icon = "NODETREE"

    armature: bpy.props.PointerProperty(
        name="Armature",
        type=bpy.types.Object,
        poll=lambda self, obj: obj.type == 'ARMATURE',
    )

    def update(self):
        """Triggers every time a node is moved, added, connected, or edited."""
        schedule_link_validation(self)
        
        tree_ptr = self.as_pointer()
        prev_cache = _TREE_TOPOLOGY_CACHE.setdefault(tree_ptr, {})
        tree_state = get_tree_state(self)
        
        valid_links = [
            link for link in self.links
            if is_socket_link_compatible(link.from_socket, link.to_socket)
        ]
        
        pg_nodes = tuple(
            node.name for node in self.nodes
            if node.bl_idname == "TGR_PP_ND_PropertyGroup"
        )
        
        pg_links = tuple(
            (link.from_node.name, link.from_socket.identifier,
             link.to_node.name, link.to_socket.identifier)
            for link in valid_links
            if link.to_node.bl_idname == "TGR_PP_ND_PropertyGroup"
            or link.to_node.bl_idname in PROPERTY_DEFINITION_NODES
        )
        
        pg_signals = (pg_nodes, pg_links)
        
        panel_nodes = tuple(
            node.name for node in self.nodes
            if node.bl_idname == "TGR_LY_ND_Panel"
        )
                
        panel_links = tuple(
            (link.from_node.name, link.from_socket.identifier,
                link.to_node.name, link.to_socket.identifier)
            for link in valid_links
            if link.to_node.bl_idname != "TGR_PP_ND_PropertyGroup"
            and link.to_node.bl_idname not in PROPERTY_DEFINITION_NODES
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
            if node.bl_idname != "TGR_PP_ND_PropertyGroup"
            and node.bl_idname not in PROPERTY_DEFINITION_NODES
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
