import os

code = r'''{% extends "base.html" %}{% block body %}<div class="row g-5"><div class="col-md-6"><img class="img-fluid w-100" src="{{url_for('static',filename=p.image)}}" alt="{{p.name}}"></div>
<div class="col-md-6"><h1>{{p.name}}</h1><h3>₹{{'{:,.0f}'.format(p.price)}}</h3><p>{{p.description}}</p><p>{{p.stock}} in stock</p>
<form method="post" action="/cart/add/{{p.id}}"><input type="hidden" name="csrf" value="{{session.csrf}}">
{% for field,values in [('size',p.sizes),('colour',p.colours)] %}<label class="form-label w-100">{{field|title}}<select class="form-select" name="{{field}}">{% for v in values.split(',') %}<option>{{v}}</option>{% endfor %}</select></label>{% endfor %}
<label class="form-label w-100">Quantity<input class="form-control" type="number" name="quantity" value="1" min="1" max="{{p.stock}}"></label>
<button class="btn btn-dark btn-lg" {{'disabled' if not p.stock}}>{{'Add to cart' if p.stock else 'Sold out'}}</button></form>
<form method="post" action="/wishlist/{{p.id}}" class="mt-2"><input type="hidden" name="csrf" value="{{session.csrf}}"><button class="btn btn-outline-dark">Add or remove from wishlist</button></form></div></div>{% endblock %}
'''

folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")
with open(os.path.join(folder, "product_details.html"), "w", encoding="utf-8") as f:
    f.write(code)
print(sorted(os.listdir(folder)))