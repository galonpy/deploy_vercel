import os
import requests
import json
#from dotenv import load_dotenv

# Load variables from .env file
#load_dotenv()

# Access the password and other variables
api_key = "eFarelnOlw38NM9VcXanA5Teg7a1TO040zVV4aL4"#os.getenv("semantic_key")

#any code other than 200 from http request
#response with will have status code
#response body will have data if response status code
#in 200 range but could have data regardless
#but usually if not succesfull 200 you dont care about that

##1. frontend user gives paper title and authors -->> 2.sent to flask server with a url-->
##3. semantic scholar api takes in paper title/authors and return first relevant paper id

def test_affiliation_semantic():
    """
    Basic example from semantic scholar documentation
    showing the affiliation field for multiple paper ids
    Returns: list of affiliation strings, or data is sometimes empty strings
    https://api.semanticscholar.org/api-docs/#tag/Author-Data/operation/post_graph_get_authors
    """
    r = requests.post(
    'https://api.semanticscholar.org/graph/v1/author/batch',
    params={'fields': 'name,affiliations'},
    json={"ids":["1741101", "1780531"]}
)
    data = r.json()#, indent=2)
    example_affiliations_returned = data[1]["affiliations"]
    assert(len(example_affiliations_returned) != 0)
    example_affiliations_missing = data[0]["affiliations"]
    assert(len(example_affiliations_missing) == 0)

test_affiliation_semantic()
