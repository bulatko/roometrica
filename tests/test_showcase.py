"""The showcase of the projects screen (roomplan/showcase.py): order and names from showcase.json, facts as the editor counts them
(floor patches without a room out of the area, room parts in), a local copy does not hide its demo, the cover route."""
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

SQ = lambda x, y, s: [[x, y], [x + s, y], [x + s, y + s], [x, y + s]]  # a square of side s: area s²


def archive(path, name, rooms, objects=3, levels=None, video=None, records=None):
    p = {'name': name, 'rooms': rooms, 'objects': [{'id': f'o{i}'} for i in range(objects)], 'walls': []}
    if levels: p['levels'] = levels
    if video: p['demoVideo'] = video
    if records: p['recordings'] = records
    with zipfile.ZipFile(path, 'w') as z: z.writestr('project.json', json.dumps(p, ensure_ascii=False))


class ShowcaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {'ROOMPLAN_DATA_DIR': self.tmp.name})
        self.env.start()
        self.d = Path(self.tmp.name)/'demo_project'
        self.d.mkdir()
        archive(self.d/'flat-a.zip', 'Квартира 1', [{'id': 'r1', 'name': 'Гостиная', 'polygon': SQ(0, 0, 4)}], video={'file': 'v.mp4', 'durationSec': 57.3})
        archive(self.d/'flat-b.zip', 'Квартира 2', [{'id': 'r1', 'name': 'Спальня', 'polygon': SQ(0, 0, 3)},
                                                     {'id': 'f1', 'name': 'Пол 1', 'patch': True, 'polygon': SQ(5, 0, 10)},
                                                     {'id': 'f2', 'name': 'Пол 2', 'polygon': SQ(20, 0, 10)}])
        archive(self.d/'office.zip', 'Офис', [{'id': 'hall', 'name': 'Холл', 'polygon': SQ(0, 0, 5), 'level': 1},
                                              {'id': 'hall__p1', 'name': 'Холл', 'patch': True, 'zone': 'hall', 'polygon': SQ(5, 0, 2), 'level': 1}],
                levels=[{'id': 1}, {'id': 2}], records=[{'id': 'a'}, {'id': 'b'}, {'id': 'c'}])
        archive(self.d/'other.zip', 'Лишнее демо', [])
        (self.d/'showcase.json').write_text(json.dumps({'title': 'Витрина', 'items': [
            {'slug': 'office', 'title': 'Офис', 'subtitle': 'Здание'},
            {'slug': 'flat-b', 'title': 'Квартира 2', 'subtitle': 'Дубай'},
            {'slug': 'missing', 'title': 'Нет архива'},
            {'slug': 'flat-a', 'title': 'Квартира 1', 'subtitle': 'Дубай, Creek Beach'}]}, ensure_ascii=False), encoding='utf-8')
        (self.d/'flat-a.cover.jpg').write_bytes(b'\xff\xd8\xff\xe0cover')
        from roomplan import showcase
        self.showcase = showcase

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_order_names_and_facts(self):
        r = self.showcase.listing()
        self.assertEqual(r['title'], 'Витрина')
        self.assertEqual([(i['id'], i['name'], i['subtitle']) for i in r['items']],
                         [('demo-office', 'Офис', 'Здание'), ('demo-flat-b', 'Квартира 2', 'Дубай'), ('demo-flat-a', 'Квартира 1', 'Дубай, Creek Beach')])
        office, flat_b, flat_a = r['items']
        self.assertEqual((office['area'], office['rooms'], office['floors'], office['records'], office['objects']), (29.0, 1, 2, 3, 3))  # the room part counts
        self.assertEqual((flat_b['area'], flat_b['rooms']), (9.0, 1))  # floor patches (patch: true, id f<N>) out: not 209
        self.assertEqual((flat_a['area'], flat_a['videoSec'], flat_a['floors'], flat_a['records']), (16.0, 57.3, 1, 0))
        self.assertIsNotNone(flat_a['cover'])
        self.assertIsNone(office['cover'])

    def test_a_local_copy_does_not_hide_its_demo(self):
        from roomplan import projects
        d = Path(self.tmp.name)/'projects'/'0123456789ab'
        d.mkdir(parents=True)
        for f in ['project.zip', 'source.zip']: (d/f).write_bytes((self.d/'flat-a.zip').read_bytes())
        (d/'meta.json').write_text(json.dumps({'name': 'Моя копия', 'demoSlug': 'flat-a', 'updated': 1}), encoding='utf-8')
        self.assertNotIn('demo-flat-a', [p['id'] for p in projects.listing()['projects']])  # the plain list hides it, as before
        self.assertIn('demo-flat-a', [i['id'] for i in self.showcase.listing()['items']])

    def test_cover(self):
        self.assertEqual(self.showcase.cover('flat-a'), (b'\xff\xd8\xff\xe0cover', 'image/jpeg'))
        with self.assertRaises(FileNotFoundError): self.showcase.cover('office')  # in the showcase, no cover
        (self.d/'other.cover.jpg').write_bytes(b'x')
        with self.assertRaises(FileNotFoundError): self.showcase.cover('other')  # a cover outside the showcase is not served
        with self.assertRaises(ValueError): self.showcase.cover('../etc')

    def test_no_file_no_showcase(self):
        (self.d/'showcase.json').unlink()
        self.assertEqual(self.showcase.listing()['items'], [])
        (self.d/'showcase.json').write_text('{broken', encoding='utf-8')
        self.assertEqual(self.showcase.listing()['items'], [])


if __name__ == '__main__':
    unittest.main()
