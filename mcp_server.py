"""Exposes Fenix's location, weather and flight tools to Claude Code / Claude Desktop as an MCP server.

Claude Code already has its own file, shell and web tools, so only the extra abilities are shared here.
Register with:  claude mcp add fenix -- C:\\Users\\YOURUSERNAME\\fenix\\.venv\\Scripts\\python.exe C:\\Users\\YOURUSERNAME\\fenix\\mcp_server.py
"""
from mcp.server.fastmcp import FastMCP

from fenix_tools import computer, flights, location, schedules, weather

mcp = FastMCP("fenix")

for fn in (location.get_location, weather.get_weather, flights.flights_nearby, flights.track_flight,
           flights.airport_activity, schedules.airport_schedule, computer.system_info):
    mcp.tool()(fn)

if __name__ == "__main__":
    mcp.run()
