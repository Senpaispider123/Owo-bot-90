import tempfile, unittest
from game import run
class Tests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.play=lambda line,u=1,s=10:run(s,u,line,d.name+'/db')
    def test_wallet(self):
        f=self.play
        f('daily')
        self.assertIn('Try again',f('daily'))
        f('hunt',2)
        f('give <@2> -5')
        f('give <@2> 20')
        self.assertIn('20 Cowoncy',f('cash',2))
        f('buy compass')
        self.assertEqual(f('inventory'),'compass')
        self.assertEqual(f('cash'),'Balance · 0 Cowoncy')
        self.assertEqual(f('cash',2,11),'Balance · 0 Cowoncy')
    def test_team(self):
        f=self.play
        f('hunt')
        f('hunt',2)
        self.assertIn('Power',f('team'))
        self.assertIn('vs',f('battle <@2>'))
        self.assertIn('Try again',f('battle <@2>'))
        f('pray <@2>')
        self.assertIn('1 reputation',f('profile',2))
        self.assertIn('10 XP',f('leaderboard'))

    def test_pray(self):
        f = self.play
        self.assertIn('Use', f('pray invalid'))
        self.assertIn('You received', f('pray'))
        self.assertIn('Try again', f('pray <@2>'))
        self.assertIn('You received', f('pray <@!2>', 2))
        self.assertIn('1 reputation', f('profile', 2))
        self.assertIn('received', f('pray <@4>', 3))
        self.assertIn('Try again', f('pray', 3))
        self.assertIn('1 reputation', f('profile', 4))
        self.assertIn('0 reputation', f('profile', 3))
