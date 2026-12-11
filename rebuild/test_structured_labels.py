import unittest
from rebuild.ma_runtime.structured_labels import explicit_values,decision,review_allowed

def row(ref,text):return dict(id=ref,text=text)

class StructureTests(unittest.TestCase):
    def test_ip_order(self):
        a=row('a:user','备用网关192.0.74.2用于照明')
        b=row('b:user','网关192.0.2.74用于水泵')
        self.assertEqual(decision('192.0.2.74用于什么？',[a,b]),(b,'competing_value'))
        self.assertEqual(decision('192.0.2.99用于什么？',[a,b]),(None,'unmatched_competing_value'))
    def test_version(self):
        self.assertEqual(explicit_values('固件版本8.4.2'),{('version','8.4.2')})
        self.assertFalse(explicit_values('电压8.4V'))
        self.assertFalse(explicit_values('版本192.0.2.74'))
        self.assertFalse(explicit_values('版本8.4.2-beta'))
    def test_identifier(self):
        self.assertEqual(explicit_values('C++与C#'),{('identifier','c++'),('identifier','c#')})
        self.assertEqual(decision('C#写什么',[row('a:user','C++写温控'),row('b:user','C#写界面')])[1],'competing_value')
    def test_dates(self):
        self.assertEqual(explicit_values('2028年2月29日'),{('date','2028-02-29')})
        self.assertFalse(explicit_values('2027-02-29'))
        self.assertFalse(explicit_values('昨天'))
    def test_protected(self):
        a=row('a:user','网关192.0.74.2')
        b=row('b:user','网关192.0.2.74')
        self.assertEqual(decision('192.0.2.74',[a,b],protected={'a:user'})[1],'protected')
        self.assertEqual(decision('192.0.2.74',[a,b],eligible=lambda c:False)[1],'unmatched_competing_value')
    def test_not_global_priority(self):
        a=row('a:user','水泵已修复')
        b=row('b:user','192.0.2.74用于水泵')
        self.assertEqual(decision('192.0.2.74',[a,b]),(None,'unchanged'))
        self.assertEqual(decision('192.0.2.74和192.0.74.2比较',[a,b]),(None,'unchanged'))
        self.assertEqual(decision('192.0.2.74',[b,a]),(None,'complete_match'))
    def test_multi_value_source(self):
        self.assertEqual(decision('192.0.2.74',[row('a:user','192.0.2.74和192.0.74.2均已设置')]),(None,'complete_match'))
    def test_boundary(self):
        self.assertFalse(explicit_values('x192.0.2.74'))
        self.assertFalse(explicit_values('192.0.2.74.1'))
        self.assertFalse(explicit_values('C++X'))
    def test_rejected_review_not_intent_override(self):
        q='192.0.2.74用于什么？'
        for intent in ('prior_statement_check','direct_correction','accuse_omission','user_self_correction'):
            self.assertTrue(review_allowed(q,intent,False,'B',False))
            self.assertFalse(review_allowed(q,intent,True,'B',False))
            self.assertFalse(review_allowed(q,intent,False,'A',False))
            self.assertFalse(review_allowed(q,intent,False,'B',True))
            self.assertFalse(review_allowed('你记错了，'+q,intent,False,'B',False))
