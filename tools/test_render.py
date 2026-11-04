from flask import Flask, render_template
import os

app = Flask(__name__)
app.template_folder = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'templates')
app.static_folder = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static')

# Mock place data
mock_place = {
    'Place_Id': 5,
    'Place_Name': 'Atlantis',
    'Category': 'Air Terjun',
    'Description': 'Air terjun yang indah dengan pemandangan alam yang menakjubkan.',
    'Rating': 4.5,
    'Lat': -6.2088,
    'Long': 106.8456,
    'image_path': 'https://source.unsplash.com/800x600/?waterfall'  # sample image
}

@app.route('/')
def test():
    return render_template(
        'place_detail.html',
        place=mock_place,
        maps_api_key=None,  # Use Leaflet fallback
        url_for=lambda *a, **kw: '',  # Mock url_for
    )

if __name__ == '__main__':
    # Print just the InfoWindow HTML part
    import re
    from jinja2 import Environment, FileSystemLoader
    env = Environment(loader=FileSystemLoader(app.template_folder))
    template = env.get_template('place_detail.html')
    rendered = template.render(
        place=mock_place,
        maps_api_key=None,
        url_for=lambda *a, **kw: '',
        current_user={'saved_recommendations': ''},
        csrf_token=lambda: 'mock-token',
    )
    
    # Extract InfoWindow HTML content
    infowindow_match = re.search(r"var\s+infoHtml\s+=\s+'([^']+)'", rendered, re.MULTILINE)
    if infowindow_match:
        print("\nInfoWindow HTML yang akan ditampilkan di peta:")
        print("-" * 50)
        html = infowindow_match.group(1).replace('\\n', '\n')
        print(html)
        print("-" * 50)
        print("\nThumbnail ada di InfoWindow?" + (" Ya!" if "<img" in html else " Tidak."))
    else:
        print("InfoWindow HTML tidak ditemukan di template yang dirender.")