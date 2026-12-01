from django.core.management.base import BaseCommand

from core.mcp_server import AdminMcpServer


class Command(BaseCommand):
    help = "Run the read-only DiskSentry admin MCP server over stdio."

    def handle(self, *args, **options):
        self.stderr.write("disksentry-admin MCP ready (read-only, stdio)")
        AdminMcpServer().serve()
