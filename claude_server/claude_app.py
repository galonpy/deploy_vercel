from flask import Flask, request, jsonify
from scholarly import scholarly

app = Flask(__name__)


def find_paper_with_citations_and_affiliations(author_name, publication_name):
    """
    Find a publication by author and title, then retrieve citing papers with author affiliations.
    
    Args:
        author_name (str): Name of the author to search for
        publication_name (str): Title or partial title of the publication
        
    Returns:
        list: A list of dictionaries containing:
            - 'title': Title of the citing paper
            - 'authors': List of author names
            - 'affiliations': List of author affiliations (if available)
    """
    
    try:
        # Step 1: Search for the publication
        print(f"Searching for publication: '{publication_name}'...")
        search_query = scholarly.search_pubs(publication_name)
        
        # Step 2: Find the publication that matches the author
        target_pub = None
        for pub in search_query:
            # Check if the author is in the publication's author list
            if 'bib' in pub and 'author' in pub['bib']:
                authors = pub['bib']['author']
                # Check if author_name matches any of the authors (case-insensitive partial match)
                for author in authors:
                    if author_name.lower() in author.lower():
                        target_pub = pub
                        print(f"Found matching publication: '{pub['bib']['title']}'")
                        break
            if target_pub:
                break
        
        if not target_pub:
            print(f"No publication found matching author '{author_name}' and title '{publication_name}'")
            return []
        
        # Step 3: Fill the publication with complete information
        print("Retrieving full publication details...")
        target_pub = scholarly.fill(target_pub)
        
        # Step 4: Get papers that cited this publication
        print("Retrieving citing papers...")
        citing_papers = []
        
        try:
            citations = scholarly.citedby(target_pub)
            
            for citation in citations:
                citation_info = {
                    'title': citation.get('bib', {}).get('title', 'N/A'),
                    'authors': [],
                    'affiliations': []
                }
                
                # Get author names from the citation
                if 'bib' in citation and 'author' in citation['bib']:
                    citation_info['authors'] = citation['bib']['author']
                
                # Get author IDs if available
                if 'author_id' in citation:
                    author_ids = citation['author_id']
                    
                    # For each author with an ID, try to get their affiliation
                    for i, author_id in enumerate(author_ids):
                        if author_id and author_id != '':
                            try:
                                # Search for author by ID to get affiliation
                                author_details = scholarly.search_author_id(author_id)
                                affiliation = author_details.get('affiliation', 'N/A')
                                citation_info['affiliations'].append(affiliation)
                            except Exception as e:
                                citation_info['affiliations'].append('N/A')
                        else:
                            citation_info['affiliations'].append('N/A')
                else:
                    # If no author IDs, fill with N/A
                    citation_info['affiliations'] = ['N/A'] * len(citation_info['authors'])
                
                citing_papers.append(citation_info)
                print(f"  Found citation: '{citation_info['title']}'")
        
        except Exception as e:
            print(f"Error retrieving citations: {e}")
            return []
        
        print(f"\nTotal citing papers found: {len(citing_papers)}")
        return citing_papers
    
    except Exception as e:
        print(f"Error: {e}")
        return []


@app.route('/citations', methods=['GET'])
def get_citations():
    """
    Endpoint to get citations for a paper.
    
    Query parameters:
        author: Name of the author
        publication: Title of the publication
    
    Example:
        GET /citations?author=Steven%20A%20Cholewiak&publication=Perception%20of%20physical%20stability
    """
    # Get query parameters
    author_name = request.args.get('author')
    publication_name = request.args.get('publication')
    
    # Validate parameters
    if not author_name:
        return jsonify({
            'error': 'Missing required parameter: author',
            'example': '/citations?author=Steven A Cholewiak&publication=Perception of physical stability'
        }), 400
    
    if not publication_name:
        return jsonify({
            'error': 'Missing required parameter: publication',
            'example': '/citations?author=Steven A Cholewiak&publication=Perception of physical stability'
        }), 400
    
    try:
        # Call the function
        results = find_paper_with_citations_and_affiliations(author_name, publication_name)
        
        # Return results
        return jsonify({
            'author': author_name,
            'publication': publication_name,
            'total_citations': len(results),
            'citing_papers': results
        }), 200
    
    except Exception as e:
        return jsonify({
            'error': f'An error occurred: {str(e)}'
        }), 500


@app.route('/', methods=['GET'])
def home():
    """
    Home endpoint with API documentation.
    """
    return jsonify({
        'message': 'Citation Finder API',
        'endpoints': {
            '/': 'This help page',
            '/citations': 'Get citations for a paper'
        },
        'usage': {
            'endpoint': '/citations',
            'method': 'GET',
            'parameters': {
                'author': 'Name of the author (required)',
                'publication': 'Title of the publication (required)'
            },
            'example': '/citations?author=Steven A Cholewiak&publication=Perception of physical stability'
        }
    }), 200


if __name__ == '__main__':
    print("Starting Citation Finder Flask Server...")
    print("Available endpoints:")
    print("  GET /          - API documentation")
    print("  GET /citations - Get citations for a paper")
    print("\nExample usage:")
    print("  http://localhost:8000/citations?author=Steven%20A%20Cholewiak&publication=Perception%20of%20physical%20stability")
    print("\n")
    app.run(debug=True, host='0.0.0.0', port=8000)
