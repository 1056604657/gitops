"""Check the entire allowed Kustomize reference graph before invoking the binary."""

import yaml
from scope import check, distinct

HEADER = {"apiVersion", "kind", "resources"}
FROZEN = (
    "apiVersion: kustomize.config.k8s.io/v1beta1\n"
    "kind: Kustomization\nresources: [resources.yaml]\n"
)


class InputLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        return distinct(self.construct_pairs(node, deep=deep))

    def compose_node(self, parent, index):
        check(not self.check_event(yaml.AliasEvent), "YAML aliases forbidden")
        return super().compose_node(parent, index)


def regular(path):
    check(
        path.resolve(strict=True) == path.absolute() and path.is_file(),
        "unsafe input path",
    )
    check(path.stat().st_size <= 1024 * 1024, "oversized input")


def inspect_directory(path, files):
    # Reject alternative kustomization filenames, symlinks and unexpected files.
    check({p.name for p in path.iterdir()} == set(files), "unexpected Kustomize input")
    for filename in files:
        regular(path / filename)


def inspect_snapshot(path):
    inspect_directory(path, ["kustomization.yaml", "resources.yaml"])
    check(
        (path / "kustomization.yaml").read_bytes() == FROZEN.encode(),
        "snapshot must be self-contained",
    )


def inspect_inputs(root, route):
    # No remote resources, Helm, plugins, extra files, or references to another project.
    paths = [
        (root / "components/workload", ["deployment.yaml", "service.yaml"], set()),
        (
            root / route.base.parents[1] / "base",
            ["../../../../components/workload"],
            {"labels", "patches"},
        ),
        (
            root / route.base / "overlay",
            ["../../../base"],
            {"replicas", "namespace", "namePrefix", "configMapGenerator", "patches"},
        ),
    ]
    for index, (directory, refs, keys) in enumerate(paths):
        inspect_directory(
            directory, ["kustomization.yaml"] + (refs if index == 0 else [])
        )
        k = yaml.load(
            (directory / "kustomization.yaml").read_bytes(), Loader=InputLoader
        )
        check(
            set(k) <= HEADER | keys and k["resources"] == refs,
            "unapproved kustomization graph",
        )
        check(
            k["apiVersion"] == "kustomize.config.k8s.io/v1beta1"
            and k["kind"] == "Kustomization",
            "kustomization",
        )
        for p in k.get("patches", []):
            check(
                set(p) == {"target", "patch"} and isinstance(p["patch"], str),
                "inline patches only",
            )
        for g in k.get("configMapGenerator", []):
            check(
                set(g) == {"name", "literals"} and g["name"] == "runtime",
                "literal config only",
            )
        if index == 2:
            check(
                k["namespace"] == route.namespace
                and k["namePrefix"] == route.service + "-",
                "incorrect overlay routing",
            )
