from random import Random

import pytest

from tools.engine.schedule import Duty, settle
from tools.engine.timeline import replay_until


def test_card_reset(world):
    rng = Random(5)
    config = world.constants["timeline"]
    team = {"a": Duty(2, 0, 8, 4, "real"), "b": Duty(2, 1, 7, 4, "sim")}
    for week in (4, 5):
        team = settle(team, "real", week, week, config, rng)
        assert team["a"].due == team["b"].due in range(week + 3, week + 6)
        assert team["a"].natural == team["b"].natural == "sim"
    assert team["a"].joined == 0
    due = team["a"].due
    assert settle({"a": team["a"]}, "sim", due, due, config, rng)["a"].natural == "real"
    with pytest.raises(ValueError):
        settle(team, "real", 5, 5, config, rng)
    for bad, kind in [(Duty(1, 0, 8, 4), "real"), (Duty(2, 0, 8, 4), "sim"),
                      (Duty(2, -100, 8, 4), "real"), (Duty(2, 0, 8, 7), "real")]:
        with pytest.raises(ValueError):
            settle(dict(team, b=bad), kind, 6, 6, config, rng)


def test_bystander_and_invitee(world):
    chars = replay_until(world, 352).characters
    assert chars["CHR-SHEN-ZHIWEI"].last_reset == chars["CHR-LU-CHEN"].last_reset
    assert chars["CHR-LU-CHEN"].last_reset[1] == "real"
    assert chars["CHR-ZHOU-HENG"].last_reset is None
    chars = replay_until(world, 674).characters
    assert chars["CHR-ZHOU-HENG"].last_reset == ("EV-V2-005B", "real")


def test_energy_and_heat(world):
    e = world.constants["energy"]
    assert e["brain_mean_gw"]/e["nutrient_efficiency"] + e["compute_mean_gw"] + e["utilities_gw"] == pytest.approx(e["total_consumption_gw"])
    net = e["crystal_net_tj_per_kg"]/e["crystal_raw_tj_per_kg"]
    assert net + e["crystal_heat_fraction"] + e["crystal_residual_fraction"] == pytest.approx(1)
    heat = e["crystal_heat_fraction"]/net
    mean = e["total_consumption_gw"] + (e["total_consumption_gw"] - e["aux_supply_gw"])*heat
    assert mean == pytest.approx(1.893, abs=.0005)
    assert mean < e["heat_rejection_design_gw"]
    assert (.5 + .1*(1+heat))*168*3.6 < e["thermal_buffer_tj"]
    assert .5 + (e["compute_peak_gw"] - e["compute_mean_gw"])*(1+heat) < e["thermal_exchange_gw"]
