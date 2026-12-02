"""A small contract evidence graph shared by the rendering tests."""

GRAPH = {
    "nodes": [
        {
            "id": "f1",
            "kind": "input",
            "label": "data/raw <&> x.csv",
            "hash": "a1b2c3d4e5f6",
        },
        {
            "id": "p1",
            "kind": "process",
            "label": "run-1",
            "script": {"file": "scripts/train.py", "hash": "0123456789abcdef"},
        },
        {
            "id": "f2",
            "kind": "output",
            "label": "results/m.json",
            "failure": {"kind": "changed", "detail": "hash differs"},
        },
        {"id": "c", "kind": "claim", "label": "acc"},
    ],
    "edges": [
        {"source": "f1", "target": "p1"},
        {"source": "p1", "target": "f2"},
        {"source": "f2", "target": "c"},
    ],
}



def node(scene, node_id):
    return next(n for n in scene.nodes if n.id == node_id)
