#!/usr/bin/env python3
"""Restore the private report cache used by the AFTT statistics generator."""

from aftt_stats.supabase_sync import restore_main


if __name__ == "__main__":
    restore_main()
