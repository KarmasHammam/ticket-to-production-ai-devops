#!/usr/bin/env python3
"""Estimates the monthly price of one instance with the public Azure price list.

The price is information only: a failure here never stops a deployment.
"""
import json
import sys
import urllib.parse
import urllib.request

REGION = "italynorth"
HOURS = 730  # usual number of hours in a month


def fetch(query):
    parameters = urllib.parse.urlencode({"currencyCode": "'EUR'", "$filter": query}, safe="'$")
    url = f"https://prices.azure.com/api/retail/prices?{parameters}"
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.load(response)["Items"]


def cheapest(items, accept):
    prices = [item["retailPrice"] for item in items
              if item["type"] == "Consumption" and item["retailPrice"] > 0 and accept(item)]
    return min(prices) if prices else None


def estimate(fetch=fetch):
    """VM, system disk and public address. Network traffic and discounts are not included."""
    vm = cheapest(
        fetch(f"armRegionName eq '{REGION}' and armSkuName eq 'Standard_D2als_v6' "
              "and priceType eq 'Consumption'"),
        lambda i: i["unitOfMeasure"] == "1 Hour" and "Windows" not in i["productName"]
        and "Spot" not in i["skuName"] and "Low Priority" not in i["skuName"])
    if vm is None:
        raise ValueError("price of the VM not found")
    parts = {"VM": vm * HOURS}

    disk = cheapest(
        fetch(f"armRegionName eq '{REGION}' and skuName eq 'E4 LRS' and priceType eq 'Consumption'"),
        lambda i: i["unitOfMeasure"] == "1/Month" and i["meterName"] in ("E4 LRS Disk", "E4 Disks"))
    if disk is not None:
        parts["disque"] = disk

    address = cheapest(
        fetch("meterName eq 'Standard IPv4 Static Public IP' and priceType eq 'Consumption'"),
        lambda i: i["unitOfMeasure"] == "1 Hour"
        and i.get("armRegionName", "") in (REGION, "", "Global"))
    if address is not None:
        parts["adresse publique"] = address * HOURS

    return {"currency": "EUR", "monthly": round(sum(parts.values()), 2), "included": list(parts)}


if __name__ == "__main__":
    try:
        cost = estimate()
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"Price not available ({type(error).__name__}: {error})")
    print(f"{cost['monthly']} {cost['currency']} per month, with: {', '.join(cost['included'])}")
