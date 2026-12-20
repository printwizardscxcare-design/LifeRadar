import unittest,tempfile,json,sqlite3,time,threading,urllib.request,urllib.parse,re
from pathlib import Path
import profiles as p, floor, history as h, mouseradar as m,lab

class LabTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=m.db_open(self.root)
        floor.init(self.db)
        p.seed(self.db)
        self.scope=('Practice','simulation','demo')
        self.t=self.db.execute("select stamp from windows where prediction='Hamster A'").fetchone()[0]

    def tearDown(self):
        self.db.close()

    def reopen(self):
        self.db.commit()
        self.db.close()
        self.db=m.db_open(self.root)

    def stats(self):
        return h.summarize(self.db,self.scope,'Hamster A',7)['total']

    def test_review(self):
        c=self.stats()
        self.assertEqual((c['pending'],c['seconds'],c['longest']),(1,80,40))
        p.review(self.db,self.scope,self.t,'!confirm')
        self.reopen()
        self.assertEqual(self.stats()['correct'],1)
        p.review(self.db,self.scope,self.t,'fan')
        self.assertEqual(self.stats()['events'],0)
        self.assertEqual(self.stats()['checked'],1)
        p.review(self.db,self.scope,self.t,'ignore')
        self.assertEqual(self.stats()['checked'],0)
        self.assertEqual(self.db.execute('select count(*) from reviews').fetchone()[0],3)

    def test_unknown(self):
        model=p.active(self.db,self.scope)[1]
        self.assertEqual(p.predict(model,[99]*6)[0],'unknown')
        self.assertEqual(p.predict({'a':model['fan'],'b':model['fan']},model['fan'][0])[0],'unknown')
        self.assertEqual(p.predict(model,model['fan'][0])[0],'fan')

    def test_isolated(self):
        with self.assertRaises(ValueError):p.train(self.db,('Practice','simulation','live'))
        with self.assertRaises(ValueError):p.create(self.db,'Unknown','Individual')
        with self.assertRaises(ValueError):p.create(self.db,'Fan','Species')
        self.assertEqual(p.create(self.db,'Bean','Individual'),'Bean')

    def test_versions(self):
        old=p.active(self.db,self.scope)[0]
        new=p.train(self.db,self.scope)
        self.assertNotEqual(old,new)
        p.select(self.db,self.scope,old)
        self.reopen()
        self.assertEqual(p.active(self.db,self.scope)[0],old)
        p.select(self.db,self.scope,0)
        self.assertFalse(p.active(self.db,self.scope)[1])

    def test_floor(self):
        item=dict(name='Test',image='data:image/jpeg;base64,/9j/2Q==',revision=0,
                  marks=[dict(kind='Room',x=.5,y=.2,label='Kitchen',sender='')])
        floor.save(self.db,item)
        self.reopen()
        self.assertEqual(floor.load(self.db,'demo')['floors'],[item])
        with self.assertRaises(ValueError):floor.save(self.db,dict(item,revision=0))

    def test_old_db(self):
        with tempfile.TemporaryDirectory() as d:
            old=sqlite3.connect(Path(d)/'motion.sqlite')
            old.execute(self.db.execute("select sql from sqlite_master where name='windows'").fetchone()[0])
            old.execute("insert into windows values(1,'run','a','live',42,2,1,1,'mouse','[]','off','tx')")
            old.commit()
            old.close()
            new=m.db_open(Path(d))
            self.assertEqual(new.execute('select effective from labeled').fetchone()[0],'mouse')
            new.close()

    def test_http(self):
        app=lab.server(self.root,True,0)
        threading.Thread(target=app.serve_forever,daemon=True).start()
        try:
            url=f'http://127.0.0.1:{app.server_port}/?page='
            for page in ['history','models','csv','map','review','profiles']:
                with urllib.request.urlopen(url+page) as r:
                    text=r.read().decode()
                    self.assertEqual(r.status,200)
            token=re.search('name="token" value="([^"]+)"',text)[1]
            data=urllib.parse.urlencode(dict(token=token,action='create',name='Bean',kind='Individual')).encode()
            with urllib.request.urlopen(url+'profiles',data) as r:
                self.assertIn('Bean',r.read().decode())
        finally:
            app.shutdown()
            app.server_close()

