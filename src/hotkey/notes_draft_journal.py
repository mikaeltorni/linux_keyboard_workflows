"""Small process-restart checkpoints in shared file-backed pages."""

import json
import mmap
import os
from pathlib import Path
from struct import Struct
import sys

# Byte zero selects one of two (offset, length) descriptors. Publish it last
# so interruption during a copy always leaves the previous snapshot readable.
_RECORD = Struct("<QQ")
_START = 1 + 2 * _RECORD.size
_INITIAL_SIZE = 128 * 1024


class DraftJournal:
    """Keep the editor snapshot independent of the much larger Notes file."""

    def __init__(self, path: Path):
        """Map the private journal once before the input loop starts.
        Parameters: self - journal; path - destination-specific recovery file.
        Returns: None
        """
        print(f"self={object.__repr__(self)} path={path}", file=sys.stderr)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            if os.fstat(fd).st_size < _INITIAL_SIZE:
                os.ftruncate(fd, _INITIAL_SIZE)
            self.pages = mmap.mmap(fd, 0, access=mmap.ACCESS_WRITE)
        finally:
            os.close(fd)
        self.offset, self.length = _RECORD.unpack_from(
            self.pages, 1 + self.pages[0] * _RECORD.size
        )
        print(None, file=sys.stderr)

    def read(self):
        """Decode the most recently published editor snapshot.
        Parameters: self - open journal.
        Returns: saved entries or None for a new journal.
        """
        print(f"self={object.__repr__(self)}", file=sys.stderr)
        result = None
        if self.length:
            result = json.loads(self.pages[self.offset:self.offset + self.length])
        print(None if result is None else "<private drafts>", file=sys.stderr)
        return result

    def publish(self, entries):
        """Switch snapshots with a single byte after copying into unused pages.
        Parameters: self - journal; entries - current private editor buffers.
        Returns: None
        """
        # Silent input path. No file opens, worker handoff or fsync per key.
        payload = json.dumps(entries, ensure_ascii=False, separators=(",", ":")).encode()
        offset = _START
        if offset + len(payload) > self.offset:
            offset = max(_START, self.offset + self.length)
        end = offset + len(payload)
        if end > len(self.pages):
            self.pages.resize(max(2 * len(self.pages), 2 * end))
        self.pages[offset:end] = payload
        slot = 1 - self.pages[0]
        _RECORD.pack_into(self.pages, 1 + slot * _RECORD.size, offset, len(payload))
        self.pages[0] = slot
        if self.length:
            self.pages[self.offset:self.offset + self.length] = bytes(self.length)
        self.offset, self.length = offset, len(payload)
