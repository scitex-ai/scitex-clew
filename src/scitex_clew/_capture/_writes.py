"""Track output files written or moved by a run."""

from __future__ import annotations

import os
import stat

from .._links import absolute, link_entries, merge_link_entries


def _rename_path(path: str | bytes, dir_fd: int) -> str:
    """Anchor a rename operand using the directory of the syscall."""
    path = os.fsdecode(path)
    if not os.path.isabs(path) and dir_fd >= 0:
        path = os.path.join(os.readlink(f"/proc/self/fd/{dir_fd}"), path)
    return absolute(path)


class WriteCapture:
    """Capture pending output paths and record surviving files at close."""

    def _init_writes(self) -> None:
        self._renamed_links: dict[tuple[str, int, int], list[dict]] = {}

    def _on_rename(self, args: tuple) -> None:
        try:
            if os.getpid() != self.pid or len(args) < 2:
                return
            src_fd, dst_fd = args[2:4] if len(args) >= 4 else (-1, -1)
            source = _rename_path(args[0], src_fd)
            destination = _rename_path(args[1], dst_fd)
            src = self.scope(source, follow_final=False)
            dst = self.scope(destination, follow_final=False)
            if src is None or dst is None:
                return
            try:
                moved = os.lstat(src[0])
            except FileNotFoundError:
                return
            self._note_rename_links(source, destination, src[0], dst[0], moved)
            if stat.S_ISLNK(moved.st_mode):
                return  # the syscall moves the link, never traverses it
            if src[0] not in self.writes and src[0] not in self._external_writes:
                return
            if dst[1]:
                self._external_writes.add(dst[0])
            else:
                self._note_write(dst[0])
        except Exception as exc:  # noqa: BLE001
            self._fail(f"rename capture: {type(exc).__name__}: {exc}")

    def _note_rename_links(self, source, destination, src, dst, moved) -> None:
        entries = []
        for path in (source, destination):
            entries.extend(
                link_entries(
                    os.path.dirname(path),
                    self.root,
                    outside=self.external_policy.records_link,
                )
            )
        identity = moved.st_dev, moved.st_ino
        entries = self._renamed_links.get((src, *identity), []) + entries
        if entries:
            self._renamed_links[dst, *identity] = entries

    def _record_rename_links(self) -> None:
        for (destination, device, inode), entries in self._renamed_links.items():
            try:
                final = os.lstat(destination)
            except OSError:
                continue
            if (final.st_dev, final.st_ino) != (device, inode):
                continue  # audit events are sent before the syscall
            real = os.path.realpath(destination)
            # For a moved symlink, the link's real target is the data file
            # Clew verifies. The leaf itself was never traversed by rename.
            merge_link_entries(
                self.links, [{**entry, "files": [real]} for entry in entries]
            )

    def _note_write(self, real: str) -> None:
        """Remember a write target (hashed at close); journal it once."""
        if real in self.writes:
            return
        self.writes.add(real)
        journal = getattr(self.tracker, "_journal", None)
        if journal is not None:
            journal.captured_write(real)

    def _record_writes(self, hash_file) -> list[str]:
        recorded = self.tracker._outputs
        outputs: list[str] = []
        with self.tracker._db._file_hashes.batch():
            for real in sorted(self.writes):
                if not os.path.isfile(real):
                    continue  # temp file removed / renamed away
                try:
                    if real in recorded and recorded[real] == hash_file(real):
                        outputs.append(real)  # stx.io.save already recorded it
                        continue
                    if self.tracker.record_output(real):
                        outputs.append(real)
                except Exception as exc:  # noqa: BLE001
                    self._fail(f"record output {real}: {type(exc).__name__}: {exc}")
        return outputs
