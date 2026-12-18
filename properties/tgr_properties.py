import bpy
from typing import Callable, Optional, Tuple


class TGR_Properties(bpy.types.PropertyGroup):
    """
    General properties to be used by the addon.
    """
    # ---- MAIN PROPERTIES ----
    # ---- EDIT MODE ----
    armature: bpy.props.PointerProperty(
        name="Armature",
        type=bpy.types.Object,
        description="Armature object to be used by the addon.",
        update=None
    )
    root_bone: bpy.props.StringProperty(
        name="Root Bone",
        description="The root bone of the armature",
        default="ROOT",
    )
    

class TGR_Collection_Properties(bpy.types.PropertyGroup):
    """ Properties to be used by the collections """
    
    edit_mode: bpy.props.BoolProperty(
        name="Edit Mode",
        description="Toggle edit mode",
        default=False
    )
    
    locked_collections_string: bpy.props.StringProperty(
        name="Locked Collections",
        description="String containing all locked collections separated by |"
    )
    
    def get_locked_state(self, collection: str) -> bool:
        """Returns True if the collection name given is in the locked collections string"""
        return collection in self.locked_collections
    
    @property
    def locked_collections(self) -> set[str]:
        return set(
            [c for c in self.locked_collections_string.split("|") if c]
        )
        
    
    def set_locked_state(self, collection: str, locked: bool = True) -> bool:
        if not collection:
            return False
        
        locked_collections = self.locked_collections
        
        if locked:
            locked_collections.add(collection)
        
        else:
            locked_collections.remove(collection)
        
        self.locked_collections_string = "|".join(locked_collections)
        return True

class TGR_RIG_UI_Properties(bpy.types.PropertyGroup):
    """ Properties for the Rig UI panel """
    
    edit_mode: bpy.props.BoolProperty(
        name="Edit Mode",
        description="Toggle edit mode for Rig UI",
        default=False
    )
    
    ui_structure: dict = {}
