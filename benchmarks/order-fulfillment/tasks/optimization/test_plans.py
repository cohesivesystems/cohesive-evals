"""Pin a greedy counterexample, alternative optimal solutions and infeasible-plan rejection."""
import unittest
from plan_oracle import optimum,validate


class PlanTests(unittest.TestCase):
    """Check the bounded oracle without using an application solver or chosen solution order."""

    def test_density_greedy_misses_two_whole_orders(self):
        """Taking the highest utility per minute prevents the unique optimum under the 40-minute limit."""
        rows={k:dict(minutes=m,value=v,scoreRevision=1) for k,m,v in (("a",24,60),("b",20,49),("c",20,49))}
        self.assertEqual(optimum(rows),(98,{frozenset(("b","c"))}))

    def test_equivalent_optima_and_duplicate_orders(self):
        """Identical costs and scores allow either singleton; the same order cannot be counted twice."""
        rows={k:dict(minutes=25,value=10,scoreRevision=1) for k in ("a","b")}
        for key in rows:
            item=dict(orderId=key,**rows[key])
            p=dict(id="one",warehouse="A",minutes=25,value=10,orders=[item])
            self.assertIsNone(validate(p,"A",rows))
            self.assertEqual(validate(dict(p,orders=[item,item]),"A",rows),"unique-selection")
