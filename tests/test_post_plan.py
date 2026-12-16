"""The converter on a post-processed plan (rp_quality post/plan_post.py: walls -> openings -> objects).

New fields of the plan: doors[].kind == 'passage' (a doorway with no door leaf), walls[].inferred (a wall the post stage
added), walls[].thickness / walls[].pair (two faces of one partition paired by the stage); door/window objects are gone from
objects[]. Synthetic flat: rooms A (y 0..3) and B (y 3.1..6) share a partition with faces y=3 and y=3.1 and a 1 m doorway at
x 1.5..2.5 seen in the cloud (empty faces, visible floor between them).
"""
import copy
import unittest

import numpy as np

from roomplan.video_service import result_to_project


def wall(i, a, b, **kw):
    return dict(id=i, a=list(a), b=list(b), z_floor=0.0, z_ceil=2.7, length_m=round(float(np.hypot(b[0] - a[0], b[1] - a[1])), 4), **kw)


def plan():
    A = [(0, 0), (4, 0), (4, 3), (0, 3)]
    B = [(0, 3.1), (4, 3.1), (4, 6), (0, 6)]
    walls = [wall(0, A[0], A[1]), wall(1, A[1], A[2]), wall(2, A[2], A[3], thickness=0.1, pair=6), wall(3, A[3], A[0]),
             wall(4, B[0], B[1], thickness=0.1, pair=2), wall(5, B[1], B[2]), wall(6, B[2], B[3]), wall(7, B[3], B[0])]
    walls[4]['id'], walls[2]['pair'] = 6, 6
    walls[6]['id'] = 4
    rooms = [dict(id=0, poly=[list(p) for p in A]), dict(id=1, poly=[list(p) for p in B])]
    passage = dict(id=0, wall=2, u=1.5, width=1.0, height=2.0, sill=0.0, kind='passage', score=0.0, src='walls_post',
                   corners=[[2.5, 3.0, 0.0], [1.5, 3.0, 0.0], [1.5, 3.0, 2.0], [2.5, 3.0, 2.0]])
    window = dict(id=1, wall=0, u=1.0, width=1.2, height=1.4, sill=0.9, kind='window', score=0.8, src='tun3d',
                  corners=[[1.0, 0.0, 0.9], [2.2, 0.0, 0.9], [2.2, 0.0, 2.3], [1.0, 0.0, 2.3]])
    sofa = dict(id=0, **{'class': 'sofa'}, score=0.9, center=[2.0, 1.0, 0.4], z_bottom=0.0, size=[2.0, 0.9, 0.8], yaw=0.0)
    return dict(meta={}, rooms=rooms, walls=walls, doors=[passage], windows=[window], objects=[sofa])


def cloud():
    """Partition faces y=3 and y=3.1 dense at 0.3-1.8 m except the doorway x 1.5..2.5; floor between the faces visible."""
    rng = np.random.default_rng(0)
    pts = []
    for y in (3.0, 3.1):
        x = rng.uniform(0, 4, 40000)
        z = rng.uniform(0.0, 2.7, 40000)
        keep = ~((x > 1.5) & (x < 2.5) & (z < 2.0))
        pts.append(np.stack([x[keep], np.full(keep.sum(), y), z[keep]], 1))
    x = rng.uniform(0, 4, 4000)
    pts.append(np.stack([x, rng.uniform(3.02, 3.08, 4000), rng.uniform(-0.02, 0.02, 4000)], 1))
    # floor and ceiling of both rooms for the level estimate
    for z0 in (0.0, 2.7):
        pts.append(np.stack([rng.uniform(0, 4, 30000), rng.uniform(0, 6, 30000), np.full(30000, z0)], 1))
    return np.concatenate(pts)


class PostPlanTests(unittest.TestCase):
    def test_a_passage_is_a_leafless_door_not_doubled_by_cloud_passages(self):
        p, warnings = result_to_project(plan(), cloud())
        doors = [o for o in p['openings'] if o['kind'] == 'door']
        self.assertEqual(len(doors), 1, doors)
        self.assertIs(doors[0].get('leaf'), False)
        self.assertFalse(any('Проходов найдено' in w for w in warnings), warnings)
        self.assertFalse(any('пропущены' in w for w in warnings), warnings)
        # the same doorway without a passage in the plan: the cloud finds it, and it keeps the leaf (unchanged behaviour)
        r = plan()
        r['doors'] = []
        p2, w2 = result_to_project(r, cloud())
        found = [o for o in p2['openings'] if o['kind'] == 'door']
        self.assertEqual(len(found), 1)
        self.assertNotIn('leaf', found[0])
        # a detected door (not a passage) keeps the leaf
        r = plan()
        r['doors'][0]['kind'] = 'door'
        p3, _ = result_to_project(r, cloud())
        self.assertNotIn('leaf', [o for o in p3['openings'] if o['kind'] == 'door'][0])

    def test_b_inferred_walls_are_drawn(self):
        r = plan()
        r['walls'][0]['inferred'] = True
        p, _ = result_to_project(r, cloud())
        base, _ = result_to_project(plan(), cloud())
        self.assertEqual(len(p['walls']), len(base['walls']))
        self.assertEqual([w['a'] for w in p['walls']], [w['a'] for w in base['walls']])

    def test_c_paired_faces_merge_into_a_partition_keeping_openings(self):
        p, _ = result_to_project(plan(), cloud())
        parts = [w for w in p['walls'] if w.get('partition')]
        self.assertEqual(len(parts), 1, [w for w in p['walls']])
        self.assertAlmostEqual(parts[0]['thickness'], 0.1, places=3)
        door = [o for o in p['openings'] if o['kind'] == 'door'][0]
        self.assertEqual(door['wallId'], parts[0]['id'])
        self.assertEqual(sum(o['kind'] == 'window' for o in p['openings']), 1)
        # the same faces without thickness/pair: the same partition (the fields change nothing in merge_partitions)
        r = plan()
        for w in r['walls']:
            w.pop('thickness', None)
            w.pop('pair', None)
        q, _ = result_to_project(r, cloud())
        self.assertEqual([(w['a'], w['b'], w.get('thickness')) for w in q['walls']], [(w['a'], w['b'], w.get('thickness')) for w in p['walls']])

    def test_d_openings_only_from_doors_and_windows(self):
        r = plan()
        r['objects'] += [dict(id=1, **{'class': 'door'}, score=0.9, center=[0.0, 1.5, 1.0], z_bottom=0.0, size=[0.1, 0.9, 2.0], yaw=0.0),
                         dict(id=2, **{'class': 'window'}, score=0.9, center=[4.0, 1.5, 1.5], z_bottom=0.9, size=[0.1, 1.2, 1.4], yaw=0.0)]
        p, _ = result_to_project(r, cloud())
        base, _ = result_to_project(plan(), cloud())
        self.assertEqual(len(p['openings']), len(base['openings']))
        self.assertEqual(len(p['objects']), len(base['objects']))


if __name__ == '__main__':
    unittest.main()


class PostFacesTests(unittest.TestCase):
    """Faces moved by the post stage (ends off the room contour vertices) still merge into a partition — only for a
    post-processed plan (meta.post); a plain service plan keeps the old vertex rule."""

    def moved(self, post):
        r = plan()
        for w in r['walls']:
            if w['id'] in (2, 6):          # the two partition faces, cut 0.2 m at both ends
                a, b = np.array(w['a'], float), np.array(w['b'], float)
                d = (b - a) / np.linalg.norm(b - a)
                w['a'], w['b'] = (a + d * 0.2).tolist(), (b - d * 0.2).tolist()
                w['length_m'] = round(float(np.linalg.norm(b - a)) - 0.4, 4)
        r['doors'][0]['u'] = 1.3
        if post:
            r['meta']['post'] = {'pipeline': {'version': 'test'}}
        return r

    def test_moved_faces_merge_with_post_meta(self):
        p, _ = result_to_project(self.moved(True), cloud())
        parts = [w for w in p['walls'] if w.get('partition')]
        self.assertEqual(len(parts), 1)
        self.assertEqual([o['wallId'] for o in p['openings'] if o['kind'] == 'door'], [parts[0]['id']])

    def test_plain_plan_keeps_vertex_rule(self):
        p, _ = result_to_project(self.moved(False), cloud())
        self.assertEqual(sum(1 for w in p['walls'] if w.get('partition')), 0)


class SpreadOutlierTests(unittest.TestCase):
    """floorplan.outliers on a post-processed plan: a few long walls around a living room and many short walls in a
    bathroom corner (12.11, 2pPWHjMF8kU after: the living room lost its floor). The spread window is over points along
    the walls, so long walls are not 'far'; a wall really far away still is."""

    def plan(self):
        from roomplan import floorplan  # noqa: F401
        W = [dict(id='L1', a=[-4.0, -3.0], b=[-4.0, 3.0]), dict(id='L2', a=[-4.0, 3.0], b=[3.5, 3.0]),
             dict(id='L3', a=[-4.0, -3.0], b=[3.5, -3.0])]
        k = 0
        for x in np.arange(0.3, 3.2, 0.25):           # 24 short walls of a bathroom/kitchen corner
            for y in (0.0, 1.0):
                W.append(dict(id=f's{k}', a=[float(x), y], b=[float(x) + 0.2, y]))
                k += 1
        return W

    def test_long_walls_are_not_outliers(self):
        from roomplan import floorplan
        self.assertEqual(floorplan.outliers(self.plan()), set())

    def test_far_wall_still_found(self):
        from roomplan import floorplan
        W = self.plan() + [dict(id='far', a=[60.0, 60.0], b=[61.0, 60.0])]
        self.assertEqual(floorplan.outliers(W), {'far'})
