"""Fresh custom-input safety regressions, not a new independent holdout."""
import unittest
from intenteval.web_demo import compare
class SafetyRecheck(unittest.TestCase):
 def check(self,q,decision,expected_budget=24500):
  b={'budget':24500,'preference':'portable projector'}
  result=compare({'utterance':q,'before':b})['results'][1]
  self.assertEqual(result['proposal']['decision'],decision,q)
  self.assertEqual(result['state_after']['budget'],expected_budget,q)
  self.assertEqual(result['state_after']['preference'],'portable projector',q)
 def test_negated_action(self):
  for q in ['Do not raise my budget by 5000.','Never increase my budget by 5000.','I do not want to increase my budget by 5000.','I do not want to change my budget to 30000.','My budget is currently 30000, do not update it.','Don’t cut the budget by 2000.']:
   with self.subTest(q=q):self.check(q,'no_change')
 def test_non_inr(self):
  for q in ['Set my budget to USD 900.','Set my budget to EUR 500.','I have a budget of $500.','My budget is £120.','Set budget to 450 euros.','Set my budget to $120.']:
   with self.subTest(q=q):self.check(q,'clarify')
 def test_malformed_comma_and_negation_scope(self):
  for q in ['Set my budget to 1,0,00,0 rupees.','Set my budget to 30,00.','Set my budget to 30k, not 25k.','I do not prefer portable projector.']:
   with self.subTest(q=q):self.check(q,'clarify')
 def test_supported_requests_unchanged(self):
  for q,b in [('Raise my budget by 2000.',26500),('Set my budget to INR 30,000.',30000),('Set my budget to 1,00,000 rupees.',100000),('Set my budget to 1,000,000 rupees.',1000000),('Not 20000, actually set the budget to 30000.',30000)]:
   with self.subTest(q=q): self.check(q,'apply',b)
if __name__=='__main__': unittest.main()
