"""Checkpoint provenance equivalence for exact reviewed runner bytes.

The ten-trial and pause controls only choose what is dispatched; the plans,
measurement inputs, timed code and terminal observation shape stay pinned.
Other runner versions and every other signature source still fail closed.
"""

COMPATIBLE_RUNNER_SHA256 = {
    "389347cfaf8a1694438ce75bba4b3da7fed923a90293c145baba34f0f7f81e98":
        "6235a3f10643b57da7199b162d762b909dc3be58ce21555fb8a96cdabb7ff9f5",
    "4462777a586b257d068c997e07ad742e84367f0caaaa5ecb6542851910a2bab2":
        "f8861dae2da67e571b4eca324f75133d3f04451239d45c4069cc30abfdd1bb58",
}
