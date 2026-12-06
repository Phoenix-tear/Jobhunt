"""Dynamic tailoring (Brief v18b): choose from any number of approved facts and projects, then render real blocks.

Modules: `terms` (job understanding), `pool` (the approved candidate pool), `scoring` (per-fact score parts),
`selection` (submodular coverage with diversity), `plan` (the optional model plan and its validation) and `engine`
(compose, fit by compiling, validate, explain). Classic tailoring is untouched and remains the default.
"""
