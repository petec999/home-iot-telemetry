#!/usr/bin/env python3
"""Exercise the actual HA adapter against small API doubles; not live HA."""
import asyncio
import importlib.util
import sys
import types
from pathlib import Path
import unittest
from unittest.mock import patch

ADAPTER=Path(__file__).resolve().parents[1]/"ha-native-rename"/"__init__.py"

class Connection:
    def __init__(self,admin=True):
        self.user=types.SimpleNamespace(is_admin=admin)
        self.results=[];self.errors=[]
    def send_result(self,i,result):
        self.results.append((i,result))
    def send_error(self,i,code,message):
        self.errors.append((i,code,message))

class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.calls=[]
        self.jobs=[]
        self.commands=[]
        package="_viomi_test_rename_adapter"
        decoder=types.ModuleType(package+".native_mrpt")
        service=types.ModuleType(package+".native_workspace_rename_service")
        service.safe_validate=lambda *a,**k:None
        vol=types.ModuleType("voluptuous")
        for name in ("Schema","Any","Required","Optional","All","Length"):
            setattr(vol,name,lambda *a,**k:a[0] if a else None)
        vol.ALLOW_EXTRA=True
        api=types.SimpleNamespace(websocket_command=lambda schema:lambda f:f,
            async_response=lambda f:f,
            async_register_command=lambda hass,command:self.commands.append(command))
        ha=types.ModuleType("homeassistant")
        components=types.ModuleType("homeassistant.components")
        components.websocket_api=api
        spec=importlib.util.spec_from_file_location(package,ADAPTER,submodule_search_locations=[str(ADAPTER.parent)])
        mod=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,{"voluptuous":vol,"homeassistant":ha,
             "homeassistant.components":components,package:mod,decoder.__name__:decoder,service.__name__:service}):
            spec.loader.exec_module(mod)
        self.mod=mod
        def submit(fn):
            self.calls.append(fn)
            job=asyncio.get_running_loop().create_future()
            self.jobs.append(job)
            return job
        self.hass=types.SimpleNamespace(data={},config=types.SimpleNamespace(path=lambda:"/config"),
                                        async_add_executor_job=submit)
        self.assertTrue(await mod.async_setup(self.hass,{}))
        self.assertEqual(self.commands,[])
        self.assertTrue(await mod.async_setup(self.hass,{mod.DOMAIN:None}))
        self.assertTrue(await mod.async_setup(self.hass,{mod.DOMAIN:None}))
        self.assertEqual(len(self.commands),1)
        self.command=self.commands[0]

    async def test_admin_single_slot_and_sanitized_errors(self):
        denied=Connection(False)
        await self.command(self.hass,denied,{"id":1,"intent":"{}"})
        self.assertEqual(denied.errors[0][1],"unauthorized")
        self.assertEqual(self.calls,[])
        a,b=Connection(),Connection()
        task=asyncio.create_task(self.command(self.hass,a,{"id":2,"intent":"{}"}))
        await asyncio.sleep(0)
        self.assertEqual(len(self.jobs),1)
        await self.command(self.hass,b,{"id":3,"intent":"{}"})
        self.assertEqual(b.errors[0][1],"busy")
        self.jobs[0].set_result(None)
        await task
        self.assertEqual(a.errors[0][1],"unqualified_preview")
        self.hass.data[self.mod.DOMAIN]["next"]=0
        task=asyncio.create_task(self.command(self.hass,a,{"id":4,"intent":"{}"}))
        await asyncio.sleep(0)
        self.jobs[1].set_exception(ValueError("secret detail"))
        await task
        self.assertEqual(a.errors[-1][1],"preview_failed")
        self.assertNotIn("secret detail",repr(a.errors))
        self.assertFalse(self.hass.data[self.mod.DOMAIN]["busy"])

    async def test_cancelled_client_does_not_open_slot(self):
        a,b=Connection(),Connection()
        task=asyncio.create_task(self.command(self.hass,a,{"id":1,"intent":"{}"}))
        await asyncio.sleep(0)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):await task
        self.assertFalse(self.jobs[0].cancelled())
        self.hass.data[self.mod.DOMAIN]["next"]=0
        await self.command(self.hass,b,{"id":2,"intent":"{}"})
        self.assertEqual(b.errors[0][1],"busy")
        self.jobs[0].set_result(None)
        await asyncio.sleep(0)
        task=asyncio.create_task(self.command(self.hass,b,{"id":3,"intent":"{}"}))
        await asyncio.sleep(0)
        self.jobs[1].set_result({"preview_only":True})
        await task
        self.assertEqual(b.results,[(3,{"preview_only":True})])

if __name__=="__main__":
    unittest.main()
