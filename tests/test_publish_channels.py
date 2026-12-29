"""Exercise channel publishing against a local bare Git repository."""

from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts.publish_channels import publish_channel


def run_git(repository: Path, *arguments: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ).stdout.strip()


class PublishChannelsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.remote = root / "remote.git"
        self.remote.mkdir()
        run_git(self.remote, "init", "--bare")
        self.source = root / "source"
        (self.source / "catalog").mkdir(parents=True)
        (self.source / "catalog" / "versions.json").write_bytes(b"{}\n")
        (self.source / ".gitattributes").write_bytes(b"*.json text eol=lf\n")
        for channel in ("stable", "preview"):
            snapshot = self.source / "data" / "versions" / channel / "1.0.0"
            snapshot.mkdir(parents=True)
            (snapshot / "manifest.json").write_bytes(b"{}\n")

    def publish(self, channel: str) -> bool:
        return publish_channel(self.source, self.remote.as_uri(), channel)

    def head(self, channel: str) -> str:
        return run_git(self.remote, "rev-parse", f"refs/heads/latest-{channel}")

    def test_unchanged_trees_do_not_push(self) -> None:
        for channel in ("stable", "preview"):
            self.assertTrue(self.publish(channel))
        heads = {channel: self.head(channel) for channel in ("stable", "preview")}
        for channel in ("stable", "preview"):
            self.assertFalse(self.publish(channel))
            self.assertEqual(self.head(channel), heads[channel])

    def test_channel_change_preserves_history_and_leaves_other_channel_alone(self) -> None:
        self.publish("stable")
        self.publish("preview")
        stable = self.head("stable")
        preview = self.head("preview")
        manifest = self.source / "data" / "versions" / "preview" / "1.0.0" / "manifest.json"
        manifest.write_bytes(b'{"changed": true}\n')
        self.assertFalse(self.publish("stable"))
        self.assertTrue(self.publish("preview"))
        self.assertEqual(self.head("stable"), stable)
        self.assertEqual(run_git(self.remote, "rev-parse", f"{self.head('preview')}^"), preview)

    def test_shared_catalog_changes_both_branches(self) -> None:
        for channel in ("stable", "preview"):
            self.publish(channel)
        (self.source / "catalog" / "versions.json").write_bytes(b'{"changed": true}\n')
        for channel in ("stable", "preview"):
            previous = self.head(channel)
            self.assertTrue(self.publish(channel))
            self.assertEqual(run_git(self.remote, "rev-parse", f"{self.head(channel)}^"), previous)


if __name__ == "__main__":
    unittest.main()
