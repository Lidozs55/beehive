from copy import deepcopy

import pytest

from tools.engine.population import estimate


def test_population_flow(world):
    data = estimate(world.constants)
    assert data["二阶段晋级流入"] == pytest.approx(
        data["二阶段真实死亡"] + data["提前转任"] + data["旧模型终期需求"]
    )
    assert data["现排期终期席位"] == 312
    assert data["生产死亡"] == pytest.approx(481.8944)
    assert data["折合净功率GW"] == pytest.approx(1.88, abs=0.005)


def test_same_workload_same_expected_deaths(world):
    params = deepcopy(world.constants)
    pop = params["population"]
    pop["opening"]["outpost_workers"] = 3328 + pop["opening"]["support_roles_fte"]
    pop["production"]["trips_per_fte_real_year"] = 10
    assert estimate(params)["生产死亡"] == pytest.approx(estimate(world.constants)["生产死亡"])
