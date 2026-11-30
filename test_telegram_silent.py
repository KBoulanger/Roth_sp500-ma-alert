import os,unittest
from unittest.mock import patch
import send_spy_ma_telegram as bot

class Silent(unittest.TestCase):
    def test_silent_sends_nothing(self):
        with patch.dict(os.environ,{'TELEGRAM_SILENT':'true'}),patch.object(bot.requests,'post') as post:
            self.assertEqual(bot.send_telegram('t','c','hello'),[])
            post.assert_not_called()
    def test_default_still_sends(self):
        with patch.dict(os.environ,{'TELEGRAM_SILENT':''}),patch.object(bot.requests,'post') as post:
            post.return_value.json.return_value={'ok':True}
            bot.send_telegram('t','c','hello');post.assert_called()
if __name__=='__main__':unittest.main()
