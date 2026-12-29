"""Small deterministic CPU tests. The main skill also runs without torch."""
import unittest
import xai_torch as xai

try:
    import torch
except ModuleNotFoundError as exc:
    if exc.name != "torch":
        raise
    torch = None


@unittest.skipIf(torch is None, "optional PyTorch dependency is unavailable")
class TorchProbeTests(unittest.TestCase):
    def test_channel_averaging_can_hide_opposite_local_effects(self):
        x = torch.tensor([[[2., 1.], [2., 1.]]], requires_grad=True)
        g, = torch.autograd.grad(x[0, 0, 0] - x[0, 1, 0], x)
        maps = xai.cam_maps(x, g)
        self.assertEqual(maps["gradcam"].tolist(), [[0., 0.]])
        self.assertEqual(maps["hirescam"].tolist(), [[2., 0.]])
        signed = xai.cam_maps(x, g, relu=False)
        self.assertEqual(signed["hirescam"].tolist(), [[2., -2.]])
        self.assertFalse(signed["hirescam"].requires_grad)

    def test_rollout_against_explicit_product_and_partial_cls_mass(self):
        a = torch.tensor([[[1., 0., 0.], [1., 0., 0.], [0., 0., 1.]]])
        b = torch.tensor([[[0., 1., 0.], [0., 0., 1.], [0., 1., 0.]]])
        eye = torch.eye(3)[None]
        first = torch.stack((a, eye), 1)
        flow = (b + eye) @ ((a + eye)/2 + eye) / 4
        cls = xai.attention_rollout([first, b])
        patch = xai.attention_rollout([first, b], readout="patch")
        torch.testing.assert_close(cls, flow[:, 0, 1:])
        torch.testing.assert_close(patch, flow[:, 1:, 1:].mean(1))
        self.assertLess(cls.sum().item(), 1.)
        self.assertFalse(torch.allclose(cls, xai.attention_rollout([b, first])))
        stacked = torch.stack((a, b))
        all_tokens = xai.attention_rollout(stacked, readout="patch", cls_index=None, residual=0)
        torch.testing.assert_close(all_tokens, (b @ a).mean(1))

    def test_cav_direction_matches_finite_difference(self):
        x = torch.tensor([[[1., 2.], [3., -2.]], [[-2., 1.], [-1., -1.]]],
                         dtype=torch.float64, requires_grad=True)
        cav = torch.tensor([[5., 0.], [-1., 0.], [0., 3.]], dtype=x.dtype)

        def f(t):
            return t.square().sum((1, 2))

        g, = torch.autograd.grad(f(x).sum(), x)
        d = xai.tcav_derivatives(g, cav)
        eps = 1e-5
        delta = eps * (cav[0] / cav[0].norm())
        torch.testing.assert_close(d[:, 0], (f(x+delta) - f(x-delta)) / (2*eps))
        self.assertEqual((d > 0).float().mean(0).tolist(), [.5, .5, 0.])
        torch.testing.assert_close(d[:, 0], -d[:, 1])
        torch.testing.assert_close(xai.tcav_derivatives(g, cav, pooling="mean"), d/2)
        torch.testing.assert_close(xai.tcav_derivatives(g.sum(1), cav[0]), d[:, :1])

    def test_deletion_keeps_area_rng_and_signed_counterexample(self):
        x = torch.tensor([[10., 1., 1., 1.], [10., 1., 1., 1.]])
        ranking = torch.tensor([[4., 3., 2., 1.], [1., 2., 3., 4.]])
        areas = []

        def score(values):
            self.assertFalse(torch.is_grad_enabled())
            areas.append((values == 0).sum(1).tolist())
            return values.sum(1)

        state = torch.get_rng_state()
        result = xai.region_deletion(score, x, ranking, fraction=.25, draws=32)
        self.assertEqual(result["count"], 1)
        self.assertEqual(areas, [[0, 0]] + [[1, 1]]*34)
        self.assertTrue(torch.equal(state, torch.get_rng_state()))
        self.assertEqual(result["high_minus_low"].tolist(), [9., -9.])
        self.assertGreater(result["high_minus_random"][0].item(), 0)
        self.assertLess(result["high_minus_random"][1].item(), 0)
        rerun = xai.region_deletion(score, x, ranking, fraction=.25, draws=32)
        torch.testing.assert_close(result["random_drop"], rerun["random_drop"])

    def test_control_baseline_and_flat_map(self):
        x = torch.ones(3, 5, 2)
        out = xai.region_deletion(lambda t: t.sum((1, 2)), x, torch.ones(3, 5),
                                  fill=torch.tensor([1., .5]), fraction=.5)
        self.assertEqual(out["count"], 2)
        self.assertEqual(out["high_drop"].tolist(), [1.]*3)
        self.assertEqual(out["high_minus_random"].tolist(), [0.]*3)

    def test_autocast_does_not_erase_small_signed_concept_effects(self):
        g = torch.tensor([[1.001, -1.], [1., -1.001]])
        c = torch.ones(2)
        with torch.autocast("cpu", dtype=torch.bfloat16):
            deriv = xai.tcav_derivatives(g, c)
        self.assertEqual(deriv.dtype, torch.float32)
        self.assertGreater(deriv[0, 0].item(), 0)
        self.assertLess(deriv[1, 0].item(), 0)
        expected = xai.tcav_derivatives(g, c)
        for factor in (1.e-30, 1.e30):
            torch.testing.assert_close(xai.tcav_derivatives(g, c * factor), expected)

    def test_nonfinite_computed_effects_are_rejected(self):
        large = torch.finfo(torch.float32).max
        x = torch.full((1, 2, 2), large)
        with self.assertRaises(ValueError):
            xai.cam_maps(x, -x)
        with self.assertRaises(ValueError):
            xai.tcav_derivatives(x, torch.ones(2))
        with self.assertRaises(ValueError):
            xai.region_deletion(lambda t: (t[:, 0] * 2 - 1) * large,
                                torch.ones(1, 2), torch.tensor([[1., 0.]]))

    def test_stable_ids_keep_ties_and_random_controls_through_rebatching(self):
        x = torch.arange(1., 25.).reshape(3, 8)
        ids = ["c", "a", "b"]

        def run(t, keys):
            return xai.region_deletion(lambda a: a.sum(1), t, torch.ones_like(t),
                                       sample_ids=keys, draws=7, fraction=.25)

        results = run(x, ids)
        for order in ([1, 2, 0], [2], [0, 1]):
            alternate = run(x[order], [ids[i] for i in order])
            for key, values in results.items():
                if key != "count":
                    torch.testing.assert_close(values[order], alternate[key])
        for bad in ("abc", ["a", "b"], ["a", "a", "b"], ["a", "", "b"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                run(x, bad)

    def test_reject_invalid_inputs(self):
        x = torch.ones(2, 3, 4)
        cases = [
            lambda: xai.cam_maps(x, x[0]),
            lambda: xai.cam_maps(x, x[:1]),
            lambda: xai.cam_maps(x, x*float("nan")),
            lambda: xai.cam_maps(x.int(), x),
            lambda: xai.tcav_derivatives(x, torch.zeros(4)),
            lambda: xai.tcav_derivatives(x, torch.ones(2)),
            lambda: xai.attention_rollout([]),
            lambda: xai.attention_rollout([torch.ones(1, 2, 2)]),
            lambda: xai.attention_rollout([torch.eye(2)[None]], cls_index=None),
            lambda: xai.region_deletion(lambda t: t.sum(), x, x[..., 0]),
            lambda: xai.region_deletion(lambda t: t, x, x[..., 0], fraction=0),
            lambda: xai.region_deletion(lambda t: t, x, x[..., 0], draws=0),
        ]
        for index, case in enumerate(cases):
            with self.subTest(index=index), self.assertRaises((ValueError, TypeError)):
                case()


if __name__ == "__main__":
    unittest.main()
