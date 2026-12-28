import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, call
import yaml
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'bin'))
import enroll_existing_web_batch as batch


class Batch(unittest.TestCase):
    def test_no_remote_command_when_full_selection_fails(self):
        with patch.object(sys,'argv',['test','/current','/manifest']), patch.object(batch,'selected',side_effect=ValueError('invalid')),             patch.object(batch.subprocess,'run') as run:
            with self.assertRaises(ValueError):
                batch.main()
            run.assert_not_called()

    def test_selected_qms_only_in_order(self):
        rows=[['/current','/first'],['/current','/second']]
        with patch.object(sys,'argv',['test','/current','/manifest','--ask-pass']), patch.object(batch,'selected',return_value=rows),             patch.object(batch.subprocess,'run') as run:
            batch.main()
            expected=[call(['bash',str(ROOT/'bin/enroll-managed-existing-web.sh'),*r,'--ask-pass'],
                           cwd=ROOT,pass_fds=(8,),check=True) for r in rows]
            self.assertEqual(run.call_args_list,expected)

    def test_explicit_approval_mandatory(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'manifest.yml'
            path.write_text(yaml.safe_dump({'authorize':False}))
            path.chmod(0o600)
            with patch.object(batch,'require_operation_lock'),patch.object(batch.subprocess,'run') as run:
                with self.assertRaises(ValueError):
                    batch.selected(Path(temp),path)
                run.assert_not_called()


if __name__=='__main__':
    unittest.main()
