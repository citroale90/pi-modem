import unittest,tempfile
from pathlib import Path
from rx_source import sample

class TestCounters(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name)
        self.net=self.root/'sys/class/net/wwan0'
        self.mask=self.net/'queues/rx-0/rps_cpus'
        self.mask.parent.mkdir(parents=True)
        self.mask.write_text('f\n')
        (self.net/'ifindex').write_text('11')
        (self.net/'statistics').mkdir()
        for k in ('bytes','dropped','errors'):(self.net/'statistics'/('rx_'+k)).write_text('12')
        (self.root/'proc').mkdir()
        (self.root/'proc/stat').write_text(''.join(f'cpu{i} 1 2 3 4 5 6 7 8 9 10\n' for i in range(4)))
    def test_correct_ticks(self):
        x=sample(self.root)
        self.assertEqual(x['cpu'][0],[36,27,7])
        self.assertEqual(x['selected'],[0,1,2,3])
    def test_active_vector_only(self):
        pci=self.root/'sys/devices/controller'
        dev=pci/'usb/port'
        dev.mkdir(parents=True)
        (self.net/'device').symlink_to(dev)
        (pci/'class').write_text('0x0c0330')
        (pci/'msi_irqs').mkdir()
        for irq in ('310','311'):
            (pci/'msi_irqs'/irq).touch()
            d=self.root/'sys/kernel/irq'/irq
            d.mkdir(parents=True)
            (d/'actions').write_text('xhci_hcd' if irq=='310' else '')
        live=self.root/'proc/irq/310'
        live.mkdir(parents=True)
        (live/'effective_affinity_list').write_text('2')
        s=sample(self.root)
        self.assertEqual((s['irq'],s['irq_cpu']),(310,2))
        (d/'actions').write_text('xhci_hcd')
        self.assertNotIn('irq',sample(self.root))

    def test_off(self):
        self.mask.write_text('0')
        self.assertEqual(sample(self.root)['selected'],[])
    def test_missing(self):
        self.mask.unlink()
        self.assertEqual(sample(self.root),{'ok':False})
    def test_invalid(self):
        self.mask.write_text('n/a')
        self.assertEqual(sample(self.root),{'ok':False})
