"""Phase 3.3 particle-cloud and statistics-glow tests (Qt offscreen, unittest)."""
import os
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from faris.ui.app import create_application  # noqa: E402
from faris.ui.particle_cloud import create_particle_cloud  # noqa: E402
from faris.ui.widgets import Card, StatTile  # noqa: E402

_APP = None


def app():
    global _APP
    if _APP is None:
        _APP = create_application([])
    return _APP


def pump(seconds=0.1):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app().processEvents()
        time.sleep(0.01)
    app().processEvents()


class ParticleCloudTests(unittest.TestCase):
    def make_cloud(self, **kwargs):
        app()
        cloud = create_particle_cloud(parent=None, variant="core", **kwargs)
        cloud.resize(420, 420)
        cloud.show()
        pump(0.05)
        self.addCleanup(cloud.shutdown)
        return cloud

    def test_default_particle_count_is_1200_and_can_be_configured(self):
        default = self.make_cloud()
        small = self.make_cloud(particle_count=150)
        self.assertEqual(default.particle_count, 1200)
        self.assertEqual(small.particle_count, 150)

    def test_chain_starts_only_when_speaking_and_fades_after_speech(self):
        cloud = self.make_cloud()
        self.assertEqual(cloud.chain_length, 0)
        cloud.set_state("listening")
        cloud.set_level(0.9)
        pump(0.4)
        self.assertEqual(cloud.chain_length, 0)

        cloud.set_state("speaking")
        pump(0.75)
        self.assertGreater(cloud.chain_length, 0)
        self.assertLessEqual(cloud.chain_length, 18)

        cloud.set_state("idle")
        pump(1.1)
        self.assertEqual(cloud.chain_length, 0)

    def test_non_audio_states_do_not_invent_a_level(self):
        cloud = self.make_cloud()
        for state in ("idle", "processing", "error", "offline"):
            cloud.set_state(state)
            pump(0.05)
            self.assertEqual(cloud.level, 0.0)
        cloud.set_state("listening")
        cloud.set_level(0.42)
        self.assertAlmostEqual(cloud.level, 0.42, places=5)


class StatTileGlowTests(unittest.TestCase):
    @staticmethod
    def _outer_blue(image):
        values = []
        for y in range(1, 6):
            for x in range(24, image.width() - 24, 4):
                values.append(image.pixelColor(x, y).blue())
        return sum(values) / len(values)

    def test_stat_tiles_have_stronger_outer_glow_than_plain_cards(self):
        app()
        tile = StatTile("Conversations", "3")
        card = Card()
        for widget in (tile, card):
            widget.resize(180, 86)
            widget.show()
        pump(0.05)
        tile_image = tile.grab().toImage()
        card_image = card.grab().toImage()
        self.assertGreater(
            self._outer_blue(tile_image) - self._outer_blue(card_image), 35.0)

    def test_hover_strengthens_stat_tile_glow(self):
        app()
        tile = StatTile("Messages", "12")
        tile.resize(180, 86)
        tile.show()
        pump(0.05)
        tile.leaveEvent(None)
        pump(0.05)
        normal = self._outer_blue(tile.grab().toImage())
        tile.enterEvent(None)
        pump(0.05)
        hovered = self._outer_blue(tile.grab().toImage())
        self.assertGreater(hovered - normal, 12.0)


if __name__ == "__main__":
    unittest.main()
