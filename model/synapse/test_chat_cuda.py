import unittest

import torch
from torch import nn

from chat_preferences import orpo_loss
from sft_board_cases import PROBES
from train_chat_cuda import Adapter, collate, epoch_batches, schedule


class TestChatTraining(unittest.TestCase):
    def test_assistant_only_and_padding(self):
        x, y = collate([
            ([1,4,90,2,5,91,2,6,92,2], [0,0,0,0,0,0,0,0,1,1]),
            ([1,5,50,2,6,80,2], [0,0,0,0,0,1,1]),
        ], torch.device("cpu"))
        self.assertEqual(x.shape,y.shape)
        self.assertEqual(y[0].tolist(),[-100]*7+[92,2])
        self.assertEqual(y[1].tolist(),[-100]*4+[80,2]+[-100]*3)

    def test_schedule(self):
        self.assertAlmostEqual(schedule(1,1000,.04),.0001/40)
        self.assertAlmostEqual(schedule(40,1000,.04),.0001)
        self.assertAlmostEqual(schedule(1000,1000,.04),.00001)

    def test_epochs_cover_examples(self):
        examples=[([1,2]*(i%10+1),[]) for i in range(533)]
        ordered=epoch_batches(examples,32,741,2)
        self.assertEqual(len(ordered),17)
        self.assertEqual(sorted(i for batch in ordered for i in batch),list(range(len(examples))))
        self.assertEqual(ordered,epoch_batches(examples,32,741,2))

    def test_initial_adapter_preserves_base_predictions(self):
        original=nn.Linear(8,10,bias=False).requires_grad_(False)
        wrapped=Adapter(original,4)
        inputs=torch.randn(2,8)
        torch.testing.assert_close(wrapped(inputs),original(inputs),rtol=0,atol=0)

    def test_gold_have_four_balanced_categories(self):
        self.assertEqual([len(entries) for entries in PROBES.values()],[10,10,10,10])
        self.assertEqual(len({prompt for entries in PROBES.values() for prompt,_ in entries}),40)

    def test_preference_objective_rewards_chosen_and_penalizes_rejected(self):
        chosen = torch.tensor([-0.25, -3.5], requires_grad=True)
        rejected = torch.tensor([-3.5, -0.25], requires_grad=True)
        loss = orpo_loss(chosen, rejected, .1)
        self.assertLess(loss[0].item(), loss[1].item())
        loss.sum().backward()
        self.assertTrue(torch.all(chosen.grad < 0))
        self.assertTrue(torch.all(rejected.grad > 0))


if __name__=="__main__":
    unittest.main()
