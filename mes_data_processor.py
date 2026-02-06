import re
import string

class MESDataProcessor:
    """Process MES data for laser marking with configurable filtering and trimming"""
    
    def __init__(self, config=None):
        self.config = config or self._get_default_config()
    
    def _get_default_config(self):
        """Get default processing configuration"""
        return {
            'enabled': True,
            'trim_whitespace': True,
            'remove_special_chars': False,
            'max_length': 50,
            'prefix_remove': '',
            'suffix_remove': '',
            'custom_filters': [
                {
                    'name': 'Remove Extra Spaces',
                    'enabled': True,
                    'type': 'replace',
                    'find': '\\s+',
                    'replace': ' ',
                    'description': 'Replace multiple spaces with single space'
                },
                {
                    'name': 'Remove Line Breaks',
                    'enabled': True,
                    'type': 'replace',
                    'find': '\\n|\\r',
                    'replace': '',
                    'description': 'Remove line breaks and carriage returns'
                }
            ],
            'data_extraction': {
                'enabled': False,
                'start_marker': '',
                'end_marker': '',
                'regex_pattern': '',
                'field_separator': ',',
                'field_index': 0
            }
        }
    
    def process_data(self, raw_data):
        """
        Process raw MES data according to configuration
        
        Args:
            raw_data (str): Raw MES data from socket
            
        Returns:
            str: Processed data ready for laser marking
        """
        if not self.config['enabled'] or not raw_data:
            return raw_data
        
        processed_data = str(raw_data)
        
        # Step 1: Data extraction (if enabled)
        if self.config['data_extraction']['enabled']:
            processed_data = self._extract_data(processed_data)
        
        # Step 2: Apply custom filters
        processed_data = self._apply_custom_filters(processed_data)
        
        # Step 3: Basic processing
        processed_data = self._apply_basic_processing(processed_data)
        
        return processed_data
    
    def _extract_data(self, data):
        """Extract specific data using configured method"""
        extraction_config = self.config['data_extraction']
        
        # Method 1: Start/End markers
        if extraction_config['start_marker'] and extraction_config['end_marker']:
            start_idx = data.find(extraction_config['start_marker'])
            if start_idx != -1:
                start_idx += len(extraction_config['start_marker'])
                end_idx = data.find(extraction_config['end_marker'], start_idx)
                if end_idx != -1:
                    return data[start_idx:end_idx]
        
        # Method 2: Regex pattern
        elif extraction_config['regex_pattern']:
            match = re.search(extraction_config['regex_pattern'], data)
            if match:
                return match.group(0)
        
        # Method 3: Field separator (CSV-like)
        elif extraction_config['field_separator']:
            fields = data.split(extraction_config['field_separator'])
            field_index = extraction_config['field_index']
            if 0 <= field_index < len(fields):
                return fields[field_index]
        
        return data
    
    def _apply_custom_filters(self, data):
        """Apply custom regex-based filters"""
        for filter_config in self.config['custom_filters']:
            if not filter_config['enabled']:
                continue
            
            try:
                if filter_config['type'] == 'replace':
                    data = re.sub(filter_config['find'], filter_config['replace'], data)
                elif filter_config['type'] == 'remove':
                    data = re.sub(filter_config['find'], '', data)
                elif filter_config['type'] == 'extract':
                    match = re.search(filter_config['find'], data)
                    if match:
                        data = match.group(0)
            except re.error as e:
                print(f"Filter error in '{filter_config['name']}': {e}")
                continue
        
        return data
    
    def _apply_basic_processing(self, data):
        """Apply basic text processing"""
        # Trim whitespace
        if self.config['trim_whitespace']:
            data = data.strip()
        
        # Remove special characters
        if self.config['remove_special_chars']:
            # Keep alphanumeric, spaces, and common punctuation
            allowed_chars = string.ascii_letters + string.digits + ' .-_'
            data = ''.join(c for c in data if c in allowed_chars)
        
        # Remove prefix
        if self.config['prefix_remove'] and data.startswith(self.config['prefix_remove']):
            data = data[len(self.config['prefix_remove']):]
        
        # Remove suffix
        if self.config['suffix_remove'] and data.endswith(self.config['suffix_remove']):
            data = data[:-len(self.config['suffix_remove'])]
        
        # Limit length
        if self.config['max_length'] > 0 and len(data) > self.config['max_length']:
            data = data[:self.config['max_length']]
        
        return data
    
    def add_custom_filter(self, name, filter_type, find_pattern, replace_with='', description=''):
        """Add a new custom filter"""
        new_filter = {
            'name': name,
            'enabled': True,
            'type': filter_type,
            'find': find_pattern,
            'replace': replace_with,
            'description': description
        }
        self.config['custom_filters'].append(new_filter)
    
    def remove_custom_filter(self, filter_name):
        """Remove a custom filter by name"""
        self.config['custom_filters'] = [
            f for f in self.config['custom_filters'] 
            if f['name'] != filter_name
        ]
    
    def update_config(self, new_config):
        """Update processing configuration"""
        self.config.update(new_config)
    
    def get_config(self):
        """Get current configuration"""
        return self.config.copy()
    
    def test_processing(self, test_data):
        """
        Test processing with sample data
        
        Args:
            test_data (str): Sample data to test
            
        Returns:
            dict: Processing results and intermediate steps
        """
        result = {
            'original': test_data,
            'steps': [],
            'final': None
        }
        
        if not self.config['enabled']:
            result['final'] = test_data
            return result
        
        current_data = str(test_data)
        result['steps'].append(('Initial', current_data))
        
        # Test extraction
        if self.config['data_extraction']['enabled']:
            extracted = self._extract_data(current_data)
            if extracted != current_data:
                result['steps'].append(('Extraction', extracted))
                current_data = extracted
        
        # Test custom filters
        for filter_config in self.config['custom_filters']:
            if filter_config['enabled']:
                try:
                    if filter_config['type'] == 'replace':
                        filtered = re.sub(filter_config['find'], filter_config['replace'], current_data)
                    elif filter_config['type'] == 'remove':
                        filtered = re.sub(filter_config['find'], '', current_data)
                    elif filter_config['type'] == 'extract':
                        match = re.search(filter_config['find'], current_data)
                        filtered = match.group(0) if match else current_data
                    else:
                        filtered = current_data
                    
                    if filtered != current_data:
                        result['steps'].append((f"Filter: {filter_config['name']}", filtered))
                        current_data = filtered
                except re.error:
                    result['steps'].append((f"Filter: {filter_config['name']}", "ERROR"))
        
        # Test basic processing
        processed = self._apply_basic_processing(current_data)
        if processed != current_data:
            result['steps'].append(('Basic Processing', processed))
        
        result['final'] = processed
        return result

# Example usage and testing
if __name__ == "__main__":
    # Test configuration
    config = {
        'enabled': True,
        'trim_whitespace': True,
        'remove_special_chars': False,
        'max_length': 20,
        'prefix_remove': 'MES:',
        'suffix_remove': '',
        'custom_filters': [
            {
                'name': 'Remove Extra Spaces',
                'enabled': True,
                'type': 'replace',
                'find': '\\s+',
                'replace': ' ',
                'description': 'Replace multiple spaces with single space'
            }
        ],
        'data_extraction': {
            'enabled': False,
            'start_marker': '',
            'end_marker': '',
            'regex_pattern': '',
            'field_separator': ',',
            'field_index': 0
        }
    }
    
    processor = MESDataProcessor(config)
    
    # Test data
    test_cases = [
        "MES:  ABC123  ",
        "MES:PART-001,STATUS:OK,DATE:2024-01-01",
        "MES:  SERIAL#XYZ789  \n\n",
        "MES:BATCH-456,QUANTITY:100,LINE:1"
    ]
    
    print("Testing MES Data Processing:")
    print("=" * 50)
    
    for test_data in test_cases:
        print(f"\nOriginal: '{test_data}'")
        result = processor.test_processing(test_data)
        print(f"Final: '{result['final']}'")
        print("Steps:")
        for step_name, step_data in result['steps']:
            print(f"  {step_name}: '{step_data}'") 