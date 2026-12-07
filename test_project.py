"""Local checks using a separate temporary database; does not modify naps.db."""
import os
import tempfile
from pathlib import Path
import unittest

# Configure the test administrator before importing the application.
os.environ['ADMIN_EMAIL'] = 'test-admin@example.invalid'
os.environ['ADMIN_PASSWORD'] = 'LocalTesting123!'
os.environ['FLASK_SECRET_KEY'] = 'test-only-not-for-deployment'
# Import in a temporary directory while preserving template/schema access.
# The existing app initialises on import; set an explicit isolated DB path instead.
with tempfile.TemporaryDirectory() as tmp:
    os.environ['NAPS_DB_PATH'] = str(Path(tmp) / 'test.db')
    from app import app
    class ProjectTests(unittest.TestCase):
        def test_portals_and_booking(self):
            with app.test_client() as c:
                for path in ('/', '/student/login', '/student/register', '/admin/login', '/static/css/style.css', '/static/css/bootstrap-custom.css', '/static/js/app.js', '/static/images/residence.svg'):
                    self.assertEqual(c.get(path).status_code, 200, path)
                self.assertEqual(c.get('/admin/dashboard').status_code, 302)
                self.assertEqual(c.post('/api/login',json={'email':os.environ['ADMIN_EMAIL'],'password':os.environ['ADMIN_PASSWORD'],'portal':'student'}).status_code,403)
                self.assertEqual(c.post('/api/login',json={'email':os.environ['ADMIN_EMAIL'],'password':os.environ['ADMIN_PASSWORD'],'portal':'admin'}).status_code,200)
                self.assertEqual(c.get('/admin/dashboard').status_code,200)
                self.assertEqual(c.get('/student/dashboard').status_code,403)
                self.assertEqual(c.post('/api/add-room',json={'name':'Test room','location':'Test location','type':'Private room','price':100,'capacity':1}).status_code,200)
                self.assertEqual(c.post('/api/rule',json={'term':'T3','capacity':1,'enabled':True}).status_code,200)
                c.post('/api/logout',json={})
                for i in (1,2):
                    email=f'test{i}@example.invalid'
                    self.assertEqual(c.post('/api/register',json={'name':f'Test student {i}','email':email,'password':'StudentTest123!'}).status_code,200)
                    self.assertEqual(c.post('/api/login',json={'email':email,'password':'StudentTest123!','portal':'student'}).status_code,200)
                    self.assertEqual(c.get('/student/dashboard').status_code,200)
                    self.assertEqual(c.get('/admin/dashboard').status_code,403)
                    self.assertEqual(c.post('/api/rule',json={'term':'T3','capacity':9,'enabled':True}).status_code,403)
                    response=c.post('/api/hold',json={'room':1,'term':'T3'})
                    self.assertEqual(response.status_code,200 if i==1 else 400)
                    c.post('/api/logout',json={})
    unittest.main(verbosity=2)
