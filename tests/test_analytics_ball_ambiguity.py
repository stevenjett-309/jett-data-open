"""Synthetic image-plane proposals. No model, footage or OpenCV required."""
import unittest

from src import analytics_ball as ball


def dot(x, score=.9, method="motion"):
    return ball.Candidate(x, 100, 10, score, (195, 205, 210), method,
                          ((x-5)/500, 95/300, (x+5)/500, 105/300))


def fork(first, *, count=4):
    return [(0., first)] + [(i*.05, [dot(15+10*i)]) for i in range(1, count)]


class BallAmbiguityTests(unittest.TestCase):
    def test_converging_paths_vote_for_both_origins_and_keep_the_common_run(self):
        for sport in ("basketball", "football", "volleyball"):
            with self.subTest(sport=sport):
                first = [dot(10), dot(20)]
                rows = fork(first)
                votes, edges = ball._evidence(rows, sport)
                self.assertEqual(votes[0], set(first))
                self.assertEqual(edges[1], {(p, dot(25)) for p in first})
                result = ball.associate(rows, sport)
                self.assertEqual(result, ball.associate(fork(first[::-1]), sport))
                self.assertEqual(result[0], {"t": 0.})
                self.assertEqual([p["trackId"] for p in result[1:]], ["B1"]*3)

    def test_a_failed_branch_neither_suppresses_nor_borrows_stronger_evidence(self):
        for weak in (.2, .5):
            first = [dot(10, weak), dot(20)]
            result = ball.associate(fork(first), "football")
            self.assertEqual(result, ball.associate(fork(first[::-1]), "football"))
            self.assertEqual(result[0]["box"], [round(n, 6) for n in first[1].box])
            # The .5 branch passes the mean score only on the fifth sample.
            # Keep it until it expires from the five-sample window.
            result = ball.associate(fork(first, count=8), "football")
            self.assertEqual(result, ball.associate(fork(first[::-1], count=8), "football"))
            self.assertEqual("box" in result[0], weak == .2)
            self.assertTrue(all("box" in p for p in result[1:]))

    def test_model_support_is_evaluated_per_branch(self):
        first = [dot(10, .30, "model"), dot(20, .70, "model")]
        # On its own, the branch containing only sub-.35 model hits fails.
        tail = [(.05, [dot(25, .30, "model")]), (.10, [dot(35, .30, "model")])]
        for order in (first, first[::-1]):
            rows = [(0., order), *tail]
            votes, _ = ball._evidence(rows, "basketball")
            self.assertEqual(votes, [{first[1]}, {tail[0][1][0]}, {tail[1][1][0]}])

    def test_dense_dispute_does_not_select_an_arbitrary_prefix_or_leak_into_later_run(self):
        # A fully connected window would have 32**5 possible five-frame paths.
        busy = [(i*.05, [dot(100+10*i+j/8) for j in range(32)]) for i in range(6)]
        tail = [(.4+i*.05, [dot(250+10*i)]) for i in range(5)]
        rows = busy + [(.30, []), (.35, [])] + tail
        result = ball.associate(rows, "volleyball")
        self.assertEqual(result, ball.associate([(t, pts[::-1]) for t, pts in rows], "volleyball"))
        self.assertFalse(any("box" in point for point in result[:8]))
        self.assertTrue(all("box" in point for point in result[8:]))


if __name__ == "__main__":
    unittest.main()
