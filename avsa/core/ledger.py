"""Global budget and one ledger entry per purchased observation."""

class Ledger:
    def __init__(self, limit):
        self.limit = limit
        self.spent = 0
        self.seen = {}
        self.steps = []

    @property
    def remaining(self):
        return self.limit - self.spent

    def buy(self, page, spec, reader, reason, target=None):
        key = page.key, spec.box, spec.size
        if spec.pixels > self.remaining or key in self.seen:
            raise ValueError("重复动作或像素预算不足")
        observation = reader(page, spec)
        if list(spec.size) != observation["size"] or list(spec.box) != observation["box"]:
            raise ValueError("读图返回的范围或分辨率不一致")
        self.seen[key] = spec, observation
        self.spent += spec.pixels
        self.steps.append({"step": len(self.steps) + 1, "page": page.key, "view": spec.key,
                           "mode": spec.scale, "size": list(spec.size), "box": list(spec.box),
                           "pixels": spec.pixels, "spent": self.spent,
                           "reason": reason, "target": target, "ocr_lines": len(observation["lines"])})
        return observation
