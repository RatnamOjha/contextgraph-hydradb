#!/usr/bin/env python3
"""Import pinned MCP tool metadata for local evaluation (initialize/tools/list only)."""
from __future__ import annotations
import argparse, asyncio
import httpx
from contextgraph import AsyncContextGraph
from contextgraph.mcp_ingestion import discover_stdio_tools

async def run(url: str, catalog: str, workspace: str) -> None:
    servers=[
        ('filesystem','npx',['--yes','@modelcontextprotocol/server-filesystem@2.4.1',workspace]),
        ('git','uvx',['mcp-server-git==2026.11.27']),
        ('context7','npx',['--yes','@upstash/context7-mcp@4.9.1']),
    ]
    tools=[]
    for name,command,args in servers:
        tools.extend(await discover_stdio_tools(server_name=name,command=command,args=args,
            env=None,cwd=None,timeout=180))
    # Store the contract as an explicitly conditional relation, never a hard
    # DEPENDS_ON edge. V2 activates it only when the task lacks a library ID.
    for tool in tools:
        if tool['name']=='context7.query-docs':
            tool['prerequisites']=[]
    async with AsyncContextGraph(url,timeout=90) as client:
        response=await client.register_tools(catalog,tools)
    async with httpx.AsyncClient(timeout=30) as client:
        result=await client.post(f"{url.rstrip('/')}/api/v1/catalogs/{catalog}/conditional-dependencies",json={"relations":[{
            "source_tool_id":f"{catalog}.context7.query-docs",
            "required_tool_id":f"{catalog}.context7.resolve-library-id",
            "condition":"context7_library_id_missing"}]})
        result.raise_for_status()
        edge=result.json()
    print(f"registered={len(response.get('registered',[]))} conditional_edges={edge['count']} catalog={catalog} version={response.get('catalog_version')}")

def main():
    p=argparse.ArgumentParser();p.add_argument('--url',default='http://127.0.0.1:8012')
    p.add_argument('--catalog',default='contextgraph-external-test');p.add_argument('--workspace',default='/tmp/contextgraph-v2-fixtures')
    a=p.parse_args();asyncio.run(run(a.url,a.catalog,a.workspace))
if __name__=='__main__':main()
