"""Pure-logic subsystems: modes, graph, persons, circadian, rules.

Modules in this package must not import Home Assistant — they operate on
plain dataclasses so they can be unit-tested without a running instance.
The coordinator provides the glue between HA state and these functions.
"""
