import html
import json
import random
import re
import time
from urllib.parse import quote

import requests

COMMONS_API = "https://commons.wikimedia.org/w/api.php"
WIKIDATA_API = "https://www.wikidata.org/w/api.php"
OAUTH_TOKEN_URL = "https://meta.wikimedia.org/w/rest.php/oauth2/access_token"
OAUTH_PROFILE_URL = "https://meta.wikimedia.org/w/rest.php/oauth2/resource/profile"


class WikimediaError(Exception):
    pass


class WikimediaAPI:
    def __init__(self, user_agent, access_token=None, session=None):
        self.http = session or requests.Session()
        self.http.headers.update({"User-Agent": user_agent})
        if access_token:
            self.http.headers["Authorization"] = f"Bearer {access_token}"

    def _request_json(self, method, url, **kwargs):
        try:
            response = self.http.request(method, url, timeout=20, **kwargs)
            response.raise_for_status()
            payload = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise WikimediaError("A Wikimedia service could not be reached.") from exc
        if payload.get("error"):
            error = payload["error"]
            raise WikimediaError(error.get("info", "Wikimedia returned an error."))
        return payload

    def random_image(self, category):
        payload = self._request_json(
            "GET",
            COMMONS_API,
            params={
                "action": "query",
                "list": "categorymembers",
                "cmtitle": category,
                "cmtype": "file",
                "cmnamespace": 6,
                "cmprop": "title|ids",
                "cmlimit": 500,
                "format": "json",
                "formatversion": 2,
            },
        )
        members = payload.get("query", {}).get("categorymembers", [])
        if not members:
            return None
        # Sample a random file from the first API batch rather than always taking
        # the category's alphabetically first entry.
        page = random.choice(members)
        detail = self._request_json(
            "GET",
            COMMONS_API,
            params={
                "action": "query",
                "pageids": page["pageid"],
                "prop": "imageinfo|categories",
                "iiprop": "url|extmetadata",
                "iiurlwidth": 800,
                "cllimit": 100,
                "format": "json",
                "formatversion": 2,
            },
        )
        pages = detail.get("query", {}).get("pages", [])
        if not pages:
            return None
        image_page = pages[0]
        image_info = (image_page.get("imageinfo") or [{}])[0]
        metadata = image_info.get("extmetadata", {})
        description = self._plain_text(
            metadata.get("ImageDescription", {}).get("value", "")
        )
        claims = self._request_json(
            "GET",
            COMMONS_API,
            params={
                "action": "wbgetentities",
                "ids": f"M{image_page['pageid']}",
                "props": "claims",
                "format": "json",
            },
        )
        entity = claims.get("entities", {}).get(f"M{image_page['pageid']}", {})
        depicts = []
        depicts.extend(self._get_p180_ids(entity))
        return {
            "pageid": image_page["pageid"],
            "title": image_page.get("title", page["title"]),
            "description": description,
            "categories": [
                category_item["title"].removeprefix("Category:")
                for category_item in image_page.get("categories", [])
            ],
            "image_url": image_info.get("thumburl") or image_info.get("url"),
            "source_url": (
                "https://commons.wikimedia.org/wiki/"
                + quote(image_page.get("title", page["title"]).replace(" ", "_"), safe=":/")
            ),
            "existing_depicts": sorted(set(depicts)),
        }

    def search_wikidata(self, query, language):
        payload = self._request_json(
            "GET",
            WIKIDATA_API,
            params={
                "action": "wbsearchentities",
                "search": query,
                "language": language,
                "uselang": language,
                "type": "item",
                "limit": 8,
                "format": "json",
            },
        )
        return [
            {
                "id": item["id"],
                "label": item.get("label", item["id"]),
                "description": item.get("description", ""),
            }
            for item in payload.get("search", [])
        ]

    def search_categories(self, query):
        search_query = query
        if not search_query.lower().startswith("category:"):
            search_query = f"Category:{search_query}"
        payload = self._request_json(
            "GET",
            COMMONS_API,
            params={
                "action": "query",
                "list": "prefixsearch",
                "pssearch": search_query,
                "psnamespace": 14,
                "pslimit": 8,
                "format": "json",
                "formatversion": 2,
            },
        )
        categories = []
        for item in payload.get("query", {}).get("prefixsearch", []):
            title = item.get("title", "")
            if title.startswith("Category:"):
                categories.append(
                    {
                        "title": title,
                        "label": title.removeprefix("Category:").replace("_", " "),
                    }
                )
        return categories

    def add_depicts(self, pageid, title, item_ids):
        token_payload = self._request_json(
            "GET",
            COMMONS_API,
            params={
                "action": "query",
                "meta": "tokens",
                "type": "csrf",
                "format": "json",
            },
        )
        csrf_token = token_payload.get("query", {}).get("tokens", {}).get("csrftoken")
        if not csrf_token:
            raise WikimediaError("Could not get an edit token. Sign in again.")
        entity_id = f"M{pageid}"
        existing_payload = self._request_json(
            "GET",
            COMMONS_API,
            params={
                "action": "wbgetentities",
                "ids": entity_id,
                "props": "claims",
                "format": "json",
            },
        )
        entity = existing_payload.get("entities", {}).get(entity_id, {})
        existing = set(self._get_p180_ids(entity))
        added = []
        for item_id in item_ids:
            if item_id in existing:
                continue
            numeric_id = int(item_id[1:])
            value = json.dumps(
                {"entity-type": "item", "numeric-id": numeric_id},
                separators=(",", ":"),
            )
            payload = self._request_json(
                "POST",
                COMMONS_API,
                data={
                    "action": "wbcreateclaim",
                    "entity": entity_id,
                    "property": "P180",
                    "snaktype": "value",
                    "value": value,
                    "summary": "Added depicts tag via TagMyImage",
                    "token": csrf_token,
                    "formatversion": 2,
                    "format": "json",
                },
                params={"maxlag": 5},
            )
            if payload.get("claim"):
                added.append(item_id)
                existing.add(item_id)
            else:
                raise WikimediaError(
                    f"Could not add {item_id} to {title}; no claim was returned."
                )
        return added

    @staticmethod
    def _get_p180_ids(entity):
        statements = entity.get("statements") or entity.get("claims") or {}
        item_ids = []
        for statement in statements.get("P180", []):
            item_id = (
                statement.get("mainsnak", {})
                .get("datavalue", {})
                .get("value", {})
                .get("id")
            )
            if item_id:
                item_ids.append(item_id)
        return sorted(set(item_ids))

    def exchange_oauth_code(self, client_id, client_secret, code, redirect_uri):
        payload = self._request_json(
            "POST",
            OAUTH_TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
            },
        )
        return self._normalize_token(payload)

    def refresh_oauth_token(self, client_id, client_secret, refresh_token):
        payload = self._request_json(
            "POST",
            OAUTH_TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "client_id": client_id,
                "client_secret": client_secret,
            },
        )
        token_data = self._normalize_token(payload)
        token_data["refresh_token"] = token_data.get("refresh_token") or refresh_token
        return token_data

    def oauth_profile(self, token):
        profile = self._request_json(
            "GET", OAUTH_PROFILE_URL, headers={"Authorization": f"Bearer {token}"}
        )
        return profile

    @staticmethod
    def _normalize_token(payload):
        access_token = payload.get("access_token")
        if not access_token:
            raise WikimediaError("Wikimedia OAuth did not return an access token.")
        expires_in = payload.get("expires_in")
        return {
            "access_token": access_token,
            "refresh_token": payload.get("refresh_token"),
            "expires_at": time.time() + int(expires_in) if expires_in else None,
        }

    @staticmethod
    def _plain_text(value):
        value = re.sub(r"<[^>]*>", " ", value or "")
        return " ".join(html.unescape(value).split())
