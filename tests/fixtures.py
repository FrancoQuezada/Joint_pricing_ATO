"""Reproducible optimization fixtures and a JSON report for their complete ledgers."""

from dataclasses import asdict, dataclass
import json
from math import isclose

from ato_pricing.baseline import build_model, solve
from ato_pricing.data import Instance, Product, Receipt, Shock
from ato_pricing.solution import Decisions
from ato_pricing.tree import ScenarioTree
from ato_pricing.uncertainty import FiniteProcess
from ato_pricing.verify import verify


@dataclass(frozen=True)
class Fixture:
    instance: Instance
    process: FiniteProcess
    objective: float
    # Pins apply to all nodes of the given period, by zero-based component/product.
    fixed_prices: tuple[tuple[int, int, float], ...] = ()
    fixed_orders: tuple[tuple[int, int, float], ...] = ()
    fixed_sales: tuple[tuple[int, int, float], ...] = ()

    def tree(self):
        return ScenarioTree(self.instance.horizon, self.process.outcomes)


def one_product(horizon, stock, *, a=7, prices=(5,), cost=2, holding=0, pipeline=()):
    return Instance(horizon, ((1,),), (Product(a, 1, prices),),
                    (cost,), (holding,), (stock,), pipeline)


def atom(delta=0, lead=1, epsilon=1):
    return ((Shock(epsilon, (delta,), (lead,)), 1.0),)


def two_demands(low, high, q=0.5, lead=1):
    return ((Shock(1, (low,), (lead,)), q), (Shock(1, (high,), (lead,)), 1 - q))


FIXTURES = {
    "V01": Fixture(one_product(1, 3, a=5, prices=(2, 4), cost=100),
                   FiniteProcess((two_demands(0, 2),)), 8),
    "V02": Fixture(one_product(1, 3, a=5, prices=(2, 4), cost=100),
                   FiniteProcess((((Shock(1, (0,), (1,)), 0.8),
                                   (Shock(1, (2,), (1,)), 0.2)),)), 6),
    "V03": Fixture(one_product(2, 1, a=11, prices=(4, 10)),
                   FiniteProcess((atom(lead=2, epsilon=1/7), two_demands(-1, 0, lead=2))),
                   5, fixed_prices=((1, 0, 4), (2, 0, 10))),
    "V04": Fixture(one_product(2, 0), FiniteProcess((atom(-2), atom())), 6),
    "V04_positive": Fixture(one_product(2, 0), FiniteProcess((atom(), atom())),
                            6, fixed_orders=((1, 0, 2),)),
    "V04_late": Fixture(one_product(2, 0), FiniteProcess((atom(lead=2), atom())),
                        -4, fixed_orders=((1, 0, 2),)),
    "V05": Fixture(one_product(4, 0, a=9),
                   FiniteProcess((atom(lead=3), atom(), atom(), atom())), 18,
                   fixed_orders=((1, 0, 4), (2, 0, 2), (3, 0, 0), (4, 0, 0)),
                   fixed_sales=((1, 0, 0), (2, 0, 0), (3, 0, 2), (4, 0, 4))),
    "V06": Fixture(one_product(2, 1, a=8, pipeline=(Receipt(2, 0, 3),)),
                   FiniteProcess((atom(), atom())), 20,
                   fixed_orders=((1, 0, 0), (2, 0, 0)), fixed_sales=((1, 0, 1), (2, 0, 3))),
    "V07": Fixture(
        Instance(1, ((1, 1), (1, 0), (0, 1)), (Product(6, 1, (5,)), Product(9, 1, (8,))),
                 (2, 2, 2), (0, 0, 0), (1, 1, 1)),
        FiniteProcess((((Shock(1, (0, 0), (1, 1, 1)), 1.0),),)), 8,
    ),
    "V08": Fixture(one_product(1, 1), FiniteProcess((atom(-4),)), 0),
    "V09": Fixture(one_product(1, 2, holding=1), FiniteProcess((atom(-2),)), -2),
    "fractional_lead": Fixture(
        one_product(2, 0, a=6.5),
        FiniteProcess((((Shock(1, (-1.5,), (1,)), 0.8),
                        (Shock(1, (-1.5,), (2,)), 0.2)), atom())),
        3,
    ),
    "conditional_purchase": Fixture(
        one_product(3, 0),
        FiniteProcess((((Shock(1, (-2,), (2,)), 0.8),
                        (Shock(1, (-2,), (3,)), 0.2)), atom(-2), atom())),
        5.2, fixed_orders=((1, 0, 2),),
    ),
}


def run_fixture(fixture):
    tree = fixture.tree()
    with build_model(fixture.instance, tree) as formulation:
        for period, product, price in fixture.fixed_prices:
            index = fixture.instance.products[product].prices.index(price)
            for node in tree.pre:
                if node.period == period:
                    formulation.model.add_constraint(formulation.price_weights[node.id][product][index] == 1)
        for period, component, quantity in fixture.fixed_orders:
            for node in tree.pre:
                if node.period == period:
                    formulation.model.add_constraint(formulation.orders[node.id][component] == quantity)
        for period, product, quantity in fixture.fixed_sales:
            for node in tree.post:
                if node.period == period:
                    formulation.model.add_constraint(formulation.sales[node.id][product] == quantity)
        result = solve(formulation)
    replay = None
    if result.decisions is not None:
        exported = json.loads(json.dumps(asdict(result.decisions), allow_nan=False))
        replay = verify(fixture.instance, tree, Decisions.from_dict(exported), result.report.objective)
    return result, replay


if __name__ == "__main__":
    report, failures = {}, []
    for name, fixture in FIXTURES.items():
        result, replay = run_fixture(fixture)
        report[name] = {
            "fixture": asdict(fixture),
            "tree": asdict(fixture.tree()),
            "solution": asdict(result),
            "verification": asdict(replay) if replay is not None else None,
        }
        if not (result.report.optimal and replay and replay.passed
                and isclose(result.report.objective, fixture.objective, abs_tol=1e-7, rel_tol=0)):
            failures.append(name)
    print(json.dumps(report, indent=2, allow_nan=False))
    raise SystemExit(bool(failures))
