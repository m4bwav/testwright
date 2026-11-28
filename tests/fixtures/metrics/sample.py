# harvestwright: kitaekatt-code-metrics https://github.com/kitaekatt/plugins-kit/tree/main/plugins/clean-code-kit tier - 2026-11-28
def simple(x):
    return x


def branchy(a, b):
    if a and b:
        return 1
    for i in range(3):
        if i:
            pass
    try:
        pass
    except ValueError:
        pass
    return [x for x in b if x]


def total_prices(items, tax):
    total = 0
    for item in items:
        if item.price > 0:
            total += item.price * tax
    print("done", total)
    return total


def sum_weights(boxes, factor):
    acc = 0
    for box in boxes:
        if box.weight > 0:
            acc += box.weight * factor
    print("finished", acc)
    return acc


def unrelated(path):
    with open(path) as fh:
        data = fh.read().split(",")
    return {k: len(k) for k in data}
