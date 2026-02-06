import json

with open('tags.json', 'r') as f:
    tags = json.load(f)

invalid_tags = []
for tag in tags:
    addr = int(tag['address'])
    ttype = tag.get('type', '')
    if ttype == 'coil':
        offset = addr - 1
        if offset < 0 or addr < 1:
            invalid_tags.append((tag, offset))
    elif ttype == 'discrete_input':
        offset = addr - 10001
        if offset < 0 or addr < 10001:
            invalid_tags.append((tag, offset))
    elif ttype == 'input_register':
        offset = addr - 30001
        if offset < 0 or addr < 30001:
            invalid_tags.append((tag, offset))
    elif ttype == 'holding_register':
        offset = addr - 40001
        if offset < 0 or addr < 40001:
            invalid_tags.append((tag, offset))

if invalid_tags:
    print("Invalid tags found:")
    for tag, offset in invalid_tags:
        print(f"Type: {tag.get('type','')}, Address: {tag.get('address','')}, Offset: {offset}, Name: {tag.get('name','')}, Desc: {tag.get('description','')}")
else:
    print("All tags are valid.")

for tag in tags:
    addr = int(tag['address'])
    ttype = tag.get('type', '')
    if ttype == 'coil':
        tag['address'] = str(addr - 1 + 1)
    elif ttype == 'discrete_input':
        tag['address'] = str(addr - 10001 + 1)
    elif ttype == 'input_register':
        tag['address'] = str(addr - 30001 + 1)
    elif ttype == 'holding_register':
        tag['address'] = str(addr - 40001 + 1)
    # else: leave as is

with open('tags.json', 'w') as f:
    json.dump(tags, f, indent=2)

print("tags.json addresses converted to offset form.") 