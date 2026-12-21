import tempfile
import unittest
from game import run


class WalletTests(unittest.TestCase):
    def test_grants_and_transfers(self):
        with tempfile.TemporaryDirectory() as folder:
            def play(line, user=1, server=7):
                return run(server, user, line, folder+'/test.db', owner_id=1)
            play('grant <@1> 10000')
            play('grant <@!2> 800')
            play('grant <@2> 900', user=2)
            play('grant <@2> -1')
            self.assertIn('800__', play('cash <@2>'))
            self.assertIn('10000 Cowoncy', play('cash'))
            self.assertIn('yourself', play('give <@1> 100'))
            self.assertIn('Insufficient', play('give <@3> 11000'))
            play('give <@3> 100')
            self.assertIn('9900 Cowoncy', play('cash'))
            self.assertIn('100__', play('cash <@3>'))
            self.assertIn('__0__', play('cash <@3>',server=8))

    def test_shared_wallet(self):
        with tempfile.TemporaryDirectory() as folder:
            def play(line, user=1):
                return run(7, user, line, folder+'/db', owner_id=1)
            play('grant <@1> 999999')
            self.assertIn('Only',play('import-wallet <@1> 20 0',2))
            self.assertEqual(play('wallet'),(999999,0))
            play('import-wallet <@1> 20 0')
            self.assertIn('Already',play('import-wallet <@1> 20 0'))
            self.assertEqual(play('deposit 19'),(1000000,19))
            self.assertIn('Insufficient',play('withdraw 20'))
            self.assertIn('1,000,019 Cowoncy',play('leaderboard'))
            self.assertEqual(play('withdraw 19'),(1000019,0))
            self.assertEqual(play('wallet',2),(0,0))

class FreeFlipTests(unittest.TestCase):
    def test_reward_every_time(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder:
            def play(line):
                return run(7, 123, line, folder+'/db')
            with patch('game.random.choice',side_effect=['Heads','Tails']):
                self.assertIn('Heads',play('cf'))
                self.assertEqual(play('wallet'),(1,0))
                self.assertIn('Tails',play('cf'))
                self.assertEqual(play('wallet'),(2,0))
            play('cf 100')
            play('cf all')
            self.assertEqual(play('wallet'),(2,0))
