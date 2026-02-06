import json
import os

class TagManager:
    def __init__(self, tags_file='tags.json'):
        self.tags_file = tags_file
        self.tags = []
        # Backward-compatible flat storage by address
        self.tag_values = {}
        # New: type-aware storage by (type, address, device)
        # Key is a tuple: (tag_type, address:int, device:str|None)
        self.tag_values_typed = {}
        self.load_tags()

    def load_tags(self):
        if os.path.exists(self.tags_file):
            with open(self.tags_file, 'r') as f:
                self.tags = json.load(f)
            for tag in self.tags:
                # Ensure address is always int
                tag['address'] = int(tag['address'])
                # Use sensible defaults per type to avoid boolean defaults for numeric registers
                if 'default' in tag and tag['default'] is not None:
                    self.tag_values[tag['address']] = tag['default']
                    key = (tag.get('type'), tag['address'], tag.get('device'))
                    self.tag_values_typed[key] = tag['default']
                else:
                    t = tag.get('type')
                    if t in ('holding_register', 'input_register'):
                        self.tag_values[tag['address']] = 0
                        key = (t, tag['address'], tag.get('device'))
                        self.tag_values_typed[key] = 0
                    else:
                        self.tag_values[tag['address']] = False
                        key = (t, tag['address'], tag.get('device'))
                        self.tag_values_typed[key] = False
        else:
            print(f"TagManager: tags file {self.tags_file} not found.")
            self.tags = []

    def list_tags(self):
        if not self.tags:
            print("TagManager: No tags loaded. Check tags.json.")
        return self.tags

    def set_value(self, address, value):
        """
        Backward-compatible setter by address only. When multiple tags share the same
        numeric address, this flat map is ambiguous. Prefer using set_value_typed().
        We keep boolean-overwrite protection for mixed-type collisions.
        """
        if address not in self.tag_values:
            print(f"TagManager: Address {address} not found in tag_values.")
        # If a register tag (holding/input) exists at this address, prefer numeric values
        try:
            addr_int = int(address)
        except (ValueError, TypeError):
            addr_int = address
        has_numeric_register = any(
            (t.get('address') == addr_int) and (t.get('type') in ('holding_register', 'input_register'))
            for t in self.tags
        )
        if has_numeric_register and isinstance(value, bool):
            return
        self.tag_values[address] = value

    def set_value_typed(self, address, tag_type, device, value):
        """Type-aware setter that isolates values per (type, address, device)."""
        try:
            addr_int = int(address)
        except (ValueError, TypeError):
            addr_int = address
        key = (tag_type, addr_int, device)
        self.tag_values_typed[key] = value

        # Also mirror to flat map for backward compatibility when no ambiguity
        # Only mirror if this (address) maps to a single tag in config
        if sum(1 for t in self.tags if t.get('address') == addr_int ) == 1:
            self.tag_values[addr_int] = value

    def get_value(self, address, tag_type=None, device=None):
        """
        If tag_type is provided, return the typed value; otherwise return flat value.
        """
        try:
            addr_int = int(address)
        except (ValueError, TypeError):
            addr_int = address
        if tag_type is not None:
            return self.tag_values_typed.get((tag_type, addr_int, device), None)
        return self.tag_values.get(addr_int,None)

    def get_all_tags_with_values(self):
        """Returns a list of all tags with their current values as 'value' field."""
        tags_with_values = []
        for tag in self.tags:
            tag_copy = dict(tag)
            key = (tag.get('type'), tag['address'], tag.get('device'))
            # Prefer typed value; fall back to flat
            value = self.tag_values_typed.get(key)
            if value is None:
                value = self.tag_values.get(tag['address'], None)
            tag_copy['value'] = value
            tags_with_values.append(tag_copy)
        return tags_with_values

    def add_tag(self, name, address, reg_type, description='', direction='input', device='', bit=''):
        """Add a new tag to the tag manager"""
        address = int(address)  # Ensure address is always int
        new_tag = {
            'name': name,
            'address': address,
            'type': reg_type,
            'description': description,
            'direction': direction,
            'device': device,
            'bit': bit
        }
        self.tags.append(new_tag)
        # Default per type: numeric registers -> 0, bits -> False
        if reg_type in ('holding_register', 'input_register'):
            self.tag_values[address] = 0
        else:
            self.tag_values[address] = False
        self.save_tags()

    def edit_tag(self, name, address, reg_type, description, direction):
        """Edit an existing tag"""
        address = int(address)  # Ensure address is always int
        for tag in self.tags:
            if tag['name'] == name:
                old_address = tag['address']
                tag['address'] = address
                tag['type'] = reg_type
                tag['description'] = description
                tag['direction'] = direction
                # Update tag_values if address changed
                if address != old_address:
                    if old_address in self.tag_values:
                        value = self.tag_values[old_address]
                        del self.tag_values[old_address]
                        self.tag_values[address] = value
                    else:
                        self.tag_values[address] = False
                self.save_tags()
                return True
        return False

    def delete_tag(self, name):
        """Delete a tag by name"""
        for i, tag in enumerate(self.tags):
            if tag['name'] == name:
                address = tag['address']
                if address in self.tag_values:
                    del self.tag_values[address]
                del self.tags[i]
                self.save_tags()
                return True
        return False

    def get_tag_info(self, address):
        """Get tag information by address"""
        address = int(address)  # Ensure address is always int
        for tag in self.tags:
            if tag['address'] == address:
                return tag
        return None

    def save_tags(self):
        """Save tags to the JSON file"""
        try:
            with open(self.tags_file, 'w') as f:
                tags_to_save = [dict(tag, address=str(tag['address'])) for tag in self.tags]
                json.dump(tags_to_save, f, indent=4)
        except Exception as e:
            print(f"Error saving tags: {e}")

    def get_tag_by_name(self, name):
        """Get tag by name"""
        for tag in self.tags:
            if tag['name'] == name:
                return tag
        return None

    def get_address_by_description(self, description, case_sensitive=False):
        """
        Get tag address by description.
        
        Args:
            description (str): The description to search for
            case_sensitive (bool): Whether the search should be case sensitive
            
        Returns:
            int/str: The address if found, None otherwise
        """
        search_desc = description if case_sensitive else description.upper()
        
        for tag in self.tags:
            tag_desc = (tag.get('description', '') or '')
            if not case_sensitive:
                tag_desc = tag_desc.upper()
            
            if search_desc in tag_desc:
                return tag['address']
        
        print(f"TagManager: No tag found with description containing '{description}'")
        return None

    def get_address_by_name(self, name, case_sensitive=False):
        """
        Get tag address by name.
        
        Args:
            name (str): The name to search for
            case_sensitive (bool): Whether the search should be case sensitive
            
        Returns:
            int/str: The address if found, None otherwise
        """
        search_name = name if case_sensitive else name.upper()
        
        for tag in self.tags:
            tag_name = tag.get('name', '')
            if not case_sensitive:
                tag_name = tag_name.upper()
            
            if search_name == tag_name:
                return tag['address']
        
        print(f"TagManager: No tag found with name '{name}'")
        return None

# Example usage:
if __name__ == "__main__":
    tm = TagManager()
    tm.add_tag('ServoReady', 100, 'coil', description='Servo ready status')
    tm.set_value('ServoReady', True)
    print(tm.get_value('ServoReady'))
    print(tm.list_tags()) 