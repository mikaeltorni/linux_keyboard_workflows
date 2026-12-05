"""Check the public license text and a compatible retained warranty disclaimer."""
from pathlib import Path

root = Path(__file__).resolve().parents[1]
license_text = (root / 'LICENSE.md').read_text()
assert 'MIT License' in license_text, 'Missing MIT license name'
assert 'Permission is hereby granted, free of charge' in license_text, 'Missing MIT permission grant'
assert 'The above copyright notice and this permission notice' in license_text
assert 'Copyright (c) 2025 Mikael Törni' in license_text
assert 'THE SOFTWARE IS PROVIDED "AS IS"' in license_text
assert 'IN NO EVENT SHALL THE' in license_text
text = (root / 'DISCLAIMER.md').read_text()
assert 'MIT License' in text and 'does not impose additional restrictions' in text
assert '“as is”' in text and 'without warranties' in text
assert '(LICENSE.md)' in (root / 'README.md').read_text()
print('PASS: complete MIT grant, retained warranty terms and compatible separate disclaimer')
