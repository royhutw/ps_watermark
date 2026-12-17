#!/usr/bin/env python3
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Mapping


_JOB_ATTRIBUTE = re.compile(
    rb'^\s*@PJL\s+SET\s+JOBATTR\s*=\s*"JobAcct([123])=([^"]*)"\s*$',
    re.IGNORECASE,
)
_UEL = b"\x1b%-12345X"


@dataclass(frozen=True)
class PrintMetadata:
    user_id: str
    computer_name: str
    user_source: str
    computer_source: str
    warnings: tuple[str, ...] = ()


def parse_job_attributes(data: bytes) -> dict[str, str]:
    ps_start = data.find(b"%!PS")
    pjl_header = data if ps_start < 0 else data[:ps_start]
    attributes: dict[str, str] = {}
    for line in pjl_header.splitlines():
        if line.startswith(_UEL):
            line = line[len(_UEL):]
        match = _JOB_ATTRIBUTE.match(line)
        if match:
            name = f"JobAcct{match.group(1).decode('ascii')}"
            value = match.group(2).decode("latin-1").strip()
            if value:
                attributes[name] = value
    return attributes


def parse_dsc_for(data: bytes) -> str | None:
    ps_start = data.find(b"%!PS")
    if ps_start < 0:
        return None
    header_end = data.find(b"%%EndComments", ps_start)
    if header_end < 0:
        page_start = data.find(b"%%Page:", ps_start)
        header_end = page_start if page_start >= 0 else min(len(data), ps_start + 65536)
    match = re.search(rb"^%%For:\s*(.*?)\s*$", data[ps_start:header_end], re.MULTILINE)
    if not match:
        return None
    value = match.group(1).decode("latin-1").strip()
    if len(value) >= 2 and value[0] == "(" and value[-1] == ")":
        value = value[1:-1]
    return value or None


def extract_metadata(data: bytes, defaults: Mapping[str, str]) -> PrintMetadata:
    attributes = parse_job_attributes(data)
    warnings = []

    user_id = attributes.get("JobAcct1")
    if user_id:
        user_source = "PJL JobAcct1"
    else:
        user_id = parse_dsc_for(data)
        if user_id:
            user_source = "DSC %%For"
        else:
            user_id = defaults["user_id"]
            user_source = "configuration default"

    computer_2 = attributes.get("JobAcct2")
    computer_3 = attributes.get("JobAcct3")
    if computer_2 and computer_3 and computer_2 != computer_3:
        warnings.append(
            "PJL JobAcct2 and JobAcct3 differ; computer name is ambiguous, using configuration default"
        )
        computer_name = defaults["computer_name"]
        computer_source = "configuration default"
    elif computer_2 and computer_3:
        computer_name = computer_2
        computer_source = "PJL JobAcct2/JobAcct3"
    elif computer_2:
        computer_name = computer_2
        computer_source = "PJL JobAcct2"
    elif computer_3:
        computer_name = computer_3
        computer_source = "PJL JobAcct3"
    else:
        computer_name = defaults["computer_name"]
        computer_source = "configuration default"

    return PrintMetadata(
        user_id=user_id,
        computer_name=computer_name,
        user_source=user_source,
        computer_source=computer_source,
        warnings=tuple(warnings),
    )
