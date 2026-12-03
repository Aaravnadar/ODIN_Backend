from flask import Blueprint, request, send_from_directory
from flask_restful import Api, Resource # used for REST API building
from api.authorize import token_required
from api.request_body import json_object
from model import account_types
from model.odin_image import IMAGE_FOLDER, image_file, image_type
from model.odin_page import OdinPage
from model.odin_section import OdinSection
from model.odin_seed import is_name
from model.odin_site import OdinSite

odin_api = Blueprint('odin_api', __name__,
                   url_prefix='/api/odin')

# API docs https://flask-restful.readthedocs.io/en/latest/api.html
api = Api(odin_api)


def _refused(what, errors):
    """The 400 an Admin's edit gets when part of it cannot be saved. Nothing of it is saved."""
    return {'message': f'The {what} could not be saved. Nothing was changed.', 'errors': errors}, 400


class OdinAPI:
    """
    The ODIN Diagnostics website's content, for its frontend to read. Reading is public on
    purpose: a visitor has no account, and everything here is shown on the public site. Changing
    it (PUT) needs an Admin's login, the same OCS login every other page uses.
    """

    class _Site(Resource):  # The basics every page shows
        def get(self): # Read method
            ''' The company name, tagline, contact details, logos, icon, footer lines and the notice every page carries '''
            site = OdinSite.current()
            if site is None:
                return {'message': 'The ODIN site content has not been set up.'}, 404
            return site.read()

        @token_required(account_types.admin_role())
        def put(self): # Update method
            ''' Changes some of the site basics: {"tagline": "...", "phone": "..."} '''
            site = OdinSite.current()
            if site is None:
                return {'message': 'The ODIN site content has not been set up.'}, 404
            changes, errors = OdinSite.checked_changes(json_object())
            if errors:
                return _refused('site basics', errors)
            return site.edit(changes).read()

    class _Pages(Resource):  # Every page, for the site menu
        def get(self): # Read method
            ''' Each page's name, title, description and menu words, in menu order '''
            pages = OdinPage.listed()
            if not pages:
                return {'message': 'The ODIN pages have not been set up.'}, 404
            return {'pages': [page.read() for page in pages]}

    class _Page(Resource):  # One page's details and sections
        def get(self): # Read method
            ''' The title, description and sections of the page named by ?name=, the sections in
            the order the page shows them '''
            name = request.args.get('name')
            if not name:
                return {'message': 'Give the page name, as in ?name=home', 'errors': {'name': 'is required'}}, 400
            # Only a well-formed name is looked up. MySQL compares text without regard to case, so
            # Home would find the home page there and not on SQLite.
            # A page is in the page list and has sections. With only one of the two there is no
            # page to show: sections alone would have no title.
            page = OdinPage.named(name) if is_name(name) else None
            sections = OdinSection.for_page(name) if page else []
            if not sections:
                return {'message': 'No ODIN page has that name.'}, 404
            details = page.read()
            return {'page': name, 'title': details['title'], 'description': details['description'],
                    'sections': [section.read() for section in sections]}

        @token_required(account_types.admin_role())
        def put(self): # Update method
            ''' Changes the title, description or menu words of the page named by ?name= '''
            name = request.args.get('name')
            if not name:
                return {'message': 'Give the page name, as in ?name=home', 'errors': {'name': 'is required'}}, 400
            page = OdinPage.named(name) if is_name(name) else None
            if page is None:
                return {'message': 'No ODIN page has that name.'}, 404
            changes, errors = OdinPage.checked_changes(json_object())
            if errors:
                return _refused('page', errors)
            return page.edit(changes).read()

    class _Section(Resource):  # One section of one page
        @token_required(account_types.admin_role())
        def put(self): # Update method
            ''' Changes the section named by ?page=&name=. A part sent as null is cleared. '''
            page, name = request.args.get('page'), request.args.get('name')
            missing = {key: 'is required' for key, value in (('page', page), ('name', name)) if not value}
            if missing:
                return {'message': 'Give the page and the section, as in ?page=home&name=hero', 'errors': missing}, 400
            section = OdinSection.named(page, name) if is_name(page) and is_name(name) else None
            if section is None:
                return {'message': 'That page has no section with that name.'}, 404
            changes, errors = section.checked_changes(json_object())
            if errors:
                return _refused('section', errors)
            return section.edit(changes).read()

    class _Image(Resource):  # One of the website's images
        def get(self): # Read method
            ''' The image file named by ?name= '''
            name = request.args.get('name')
            if not name:
                return {'message': 'Give the image name, as in ?name=logo-dark.svg'}, 400
            if image_file(name) is None:
                return {'message': 'No ODIN image has that name.'}, 404
            # An hour in the browser's cache: a page shows several images, and without it every view
            # asks for each one again, which also uses up a guest's requests for the minute.
            response = send_from_directory(IMAGE_FOLDER, name, mimetype=image_type(name), max_age=3600)
            # An SVG opened on its own address is a page of this server, and a script in one would run
            # with a signed-in visitor's login. The policy lets it draw (its own styles and the pictures
            # embedded in it) and nothing else, and nosniff keeps each file the type its name says.
            response.headers['X-Content-Type-Options'] = 'nosniff'
            response.headers['Content-Security-Policy'] = "default-src 'none'; img-src data:; style-src 'unsafe-inline'; sandbox"
            return response

    # building RESTapi endpoint
    api.add_resource(_Site, '/site')
    api.add_resource(_Pages, '/pages')
    api.add_resource(_Page, '/page')
    api.add_resource(_Section, '/section')
    api.add_resource(_Image, '/image')
