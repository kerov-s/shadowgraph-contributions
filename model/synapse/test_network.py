import unittest

import torch

from network import PROFILES, Synapse


class SynapseTests(unittest.TestCase):
    def test_parameter_count(self):
        with torch.device("meta"):
            model = Synapse(PROFILES["1b"])
        self.assertEqual(sum(weight.numel() for weight in model.parameters()), 1_003_562_496)

    def test_cached_decoding_matches_full_attention(self):
        model = Synapse(PROFILES["tiny"]).eval()
        tokens = torch.tensor([[1, 23, 461, 5, 33]])
        with torch.inference_mode():
            full, _ = model(tokens, last_only=True)
            _, cache = model(tokens[:, :-1], use_cache=True, last_only=True)
            cached, _ = model(tokens[:, -1:], cache=cache, use_cache=True, last_only=True)
        torch.testing.assert_close(full, cached, atol=1e-5, rtol=1e-5)

    def test_attention_is_causal(self):
        model = Synapse(PROFILES["tiny"]).eval()
        before = torch.tensor([[1, 11, 12, 13]])
        after = torch.tensor([[1, 11, 67, 89]])
        with torch.inference_mode():
            original, _ = model(before)
            changed, _ = model(after)
        torch.testing.assert_close(original[:, :2], changed[:, :2])


if __name__ == "__main__":
    unittest.main()
