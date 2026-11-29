import unittest

import torch

from network import PROFILES, Synapse, parameter_count


class SynapseTests(unittest.TestCase):
    def test_parameter_count(self):
        counts = {"120b": 120_030_375_936, "1b": 1_003_562_496, "small": 100_685_568}
        for name, config in PROFILES.items():
            with self.subTest(profile=name), torch.device("meta"):
                model = Synapse(config)
                actual = sum(weight.numel() for weight in model.parameters())
                self.assertEqual(actual, parameter_count(config))
                if name in counts:
                    self.assertEqual(actual, counts[name])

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

    def test_training_projection_matches_supervised_logits(self):
        model = Synapse(PROFILES["tiny"]).eval()
        tokens = torch.tensor([[1, 12, 98, 41], [2, 13, 23, 45]])
        mask = torch.tensor([[False, False, True, True], [False, True, False, True]])
        with torch.inference_mode():
            complete, _ = model(tokens)
            supervised, _ = model(tokens, logits_mask=mask)
        torch.testing.assert_close(supervised, complete[mask], atol=1e-5, rtol=1e-5)

    def test_cached_chunk_matches_full_attention(self):
        model = Synapse(PROFILES["tiny"]).eval()
        prefix = torch.tensor([[1, 11, 12]])
        chunk = torch.tensor([[13, 14, 15]])
        with torch.inference_mode():
            full, _ = model(torch.cat((prefix, chunk), dim=1))
            _, cache = model(prefix, use_cache=True)
            cached, next_cache = model(chunk, cache=cache, use_cache=True)
        self.assertEqual(next_cache[0][0].shape[2], 6)
        torch.testing.assert_close(cached, full[:, -3:], atol=1e-5, rtol=1e-5)


if __name__ == "__main__":
    unittest.main()
