from unittest import TestCase
from unittest.mock import patch
from .lobby import probe


class ShortLobby(TestCase):
    def windows(self,start):
        calls=[]
        def window(url,offset,duration=12):
            calls.append((offset,duration))
            return iter(())
        with patch("siege_ai_v2.lobby_scroll.sequence",window):
            self.assertIsNone(probe("https://example.invalid",start,[dict(uid=i,name=f"User{i}",side=1) for i in range(1,4)]))
        return calls

    def test_short_archives(self):
        self.assertEqual(self.windows(0),[])
        self.assertEqual(self.windows(7),[])
        self.assertEqual(self.windows(9),[(0,9)])
        self.assertEqual(self.windows(22),[(0,12)])
        self.assertEqual(self.windows(42),[(0,12),(12,12)])
        self.assertEqual(self.windows(60),[(0,12),(12,12)])

    def test_relative_windows(self):
        with patch("subprocess.run") as run:
            run.return_value.stdout=b""
            self.assertEqual(self.windows(4970),[(4897,12),(4922,12)])

