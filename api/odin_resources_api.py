""" The ODIN website's VR news list: read the saved links, or collect new ones """
# Written with the help of an AI tool (Claude Code).
import requests
from flask import Blueprint
from flask_restful import Api, Resource
from sqlalchemy.exc import SQLAlchemyError

from api.authorize import token_required
from api.odin_scraper import scrape_public_items
from model import account_types
from model.odin_resource import OdinResource, save_unique_items

odin_resources_api = Blueprint('odin_resources_api', __name__, url_prefix='/api/odin')
api = Api(odin_resources_api)

# The one public page the scraper reads. Its robots.txt allows every path and its headlines are
# <h3 class="entry-title"> elements that each hold a link. Only the headline and the link are kept.
SOURCE = {'name': 'Road to VR', 'url': 'https://roadtovr.com/news/'}
TAG_NAME = 'h3'
CSS_CLASS = 'entry-title'


class OdinResourcesAPI:
    """
    Collected links. Anyone reads them; an Admin runs the sync that collects new ones.
    """

    class _Resources(Resource):
        def get(self):
            ''' The saved items, newest first, and where they come from '''
            return {'source': SOURCE, 'resources': [item.read() for item in OdinResource.newest_first()]}

    class _Sync(Resource):
        @token_required(account_types.admin_role())
        def post(self):
            ''' Reads the source page once and saves the items that are new '''
            try:
                scraped = scrape_public_items(SOURCE['url'], tag_name=TAG_NAME, css_class=CSS_CLASS, delay_seconds=1)
            except requests.exceptions.RequestException:
                return {'message': 'The source page could not be read. Nothing was changed.'}, 502
            if not scraped:
                # The page answered but had no headline, so its layout changed or it sent something else
                return {'message': 'The source page had no headlines to read. Nothing was changed.'}, 502
            # The page lists its newest headline first. Saving from the bottom up gives the newest
            # one the highest number, which is the order the site shows them in.
            try:
                added = save_unique_items(scraped[::-1])
            except SQLAlchemyError:
                return {'message': 'The headlines could not be saved. Nothing was changed.'}, 500
            return {'scraped_count': len(scraped), 'new_saved_count': added}, 200

    api.add_resource(_Resources, '/resources')
    api.add_resource(_Sync, '/resources/sync')
