package main

import (
	"context"
	"encoding/json"
	"errors"
	"math"
	"regexp"
	"sort"
	"strings"
	"unicode"
)

const publicURL = "https://" + site

type citation struct {
	ID    string `json:"id"`
	Title string `json:"title"`
	URL   string `json:"url"`
}
type document struct {
	ID    string `json:"id"`
	Title string `json:"title"`
	URL   string `json:"url"`
	Text  string `json:"text"`
}
type matches struct {
	Results []citation `json:"results"`
}

type entry struct {
	doc     document
	heading string
	words   map[string]int
}

type catalog struct {
	byID      map[string]entry
	frequency map[string]int
}

var sectionID = regexp.MustCompile("^/([a-z0-9_-]+/)*(#[a-zA-Z0-9_-]+)?$")

// Tokenize identifiers as well as prose. A simple plural normalization helps
// questions such as "typed holes" find "Inspect a typed hole".
func terms(s string) []string {
	words := strings.FieldsFunc(strings.ToLower(s), func(r rune) bool {
		return !unicode.IsLetter(r) && !unicode.IsNumber(r)
	})
	for i, w := range words {
		if len(w) > 4 && !strings.HasSuffix(w, "ss") {
			words[i] = strings.TrimSuffix(w, "s")
		}
	}
	return words
}

// Obtain the only searchable bytes from the same guest-verified release as
// the site. A tool input is never interpreted as a filename, URI or program.
func readCatalog(ctx context.Context, call exchange) (*catalog, error) {
	r, err := call.request(ctx, "asset", site, "GET", "GZIP", "0", "RANGE", "0", "TARGET", "/agents/catalog.json", "VALIDATOR", "")
	if err != nil {
		return nil, err
	}
	if r.status != 200 || r.header.Get("Content-Type") != "application/json" || len(r.body) > 4<<20 {
		return nil, errors.New("cannot load public documentation catalog from guest")
	}
	var docs []document
	if err := json.Unmarshal(r.body, &docs); err != nil || len(docs) == 0 || len(docs) > 4096 {
		return nil, invalid
	}
	c := &catalog{make(map[string]entry), make(map[string]int)}
	for _, d := range docs {
		if !sectionID.MatchString(d.ID) || len(d.ID) > 512 || d.URL != publicURL+d.ID ||
			strings.TrimSpace(d.Title) == "" || len(d.Title) > 512 || strings.TrimSpace(d.Text) == "" || len(d.Text) > 64<<10 {
			return nil, invalid
		}
		if _, exists := c.byID[d.ID]; exists {
			return nil, invalid
		}
		// Keep a page's own heading separate from the shared site suffix.
		heading, _, _ := strings.Cut(d.Title, " · ")
		heading, _, _ = strings.Cut(heading, " — ")
		e := entry{d, strings.Join(keywords(terms(heading)), " "), make(map[string]int)}
		for _, word := range terms(d.Text) {
			e.words[word]++
		}
		for _, word := range terms(heading) {
			e.words[word] += 6
		}
		for _, word := range terms(d.ID) {
			e.words[word] += 2
		}
		for word := range e.words {
			c.frequency[word]++
		}
		c.byID[d.ID] = e
	}
	if _, ok := c.byID["/"]; !ok {
		return nil, invalid
	}
	return c, nil
}

// Drop English question scaffolding. Keep BAIFAI by itself for overview
// queries, without giving every page credit for the site name.
func keywords(words []string) []string {
	var result []string
	brand := false
	for _, w := range words {
		switch w {
		case "a", "an", "and", "are", "can", "do", "does", "for", "how", "i", "in", "is", "of", "on", "the", "to", "what", "where", "with":
			continue
		case "baifai":
			brand = true
		default:
			result = append(result, w)
		}
	}
	if len(result) == 0 && brand {
		return []string{"baifai"}
	}
	return result
}

// Weight rare terms and exact heading phrases. Ties always resolve to the
// same section regardless of Go map order.
func (c *catalog) search(query string) (matches, error) {
	result := matches{Results: []citation{}}
	if len(query) > 512 {
		return result, errors.New("query exceeds 512 bytes")
	}
	words := terms(query)
	if len(words) == 0 || len(words) > 32 {
		return result, errors.New("use 1 to 32 search terms")
	}
	words = keywords(words)
	type hit struct {
		score float64
		ref   citation
	}
	var hits []hit
	phrase := strings.Join(words, " ")
	for _, e := range c.byID {
		score := 0.0
		for _, w := range words {
			if n := e.words[w]; n > 0 {
				weight := math.Log(1 + float64(len(c.byID))/float64(c.frequency[w]))
				score += weight * float64(n) / (float64(n) + 2)
			}
		}
		if score == 0 {
			continue
		}
		if e.heading == phrase {
			score += 6
		} else if strings.Contains(" "+e.heading+" ", " "+phrase+" ") {
			score += 4
		}
		d := e.doc
		if d.ID == "/" && phrase == "baifai" {
			score += 10
		}
		hits = append(hits, hit{score, citation{d.ID, d.Title, d.URL}})
	}
	sort.Slice(hits, func(i, j int) bool {
		if hits[i].score == hits[j].score {
			return hits[i].ref.ID < hits[j].ref.ID
		}
		return hits[i].score > hits[j].score
	})
	for _, h := range hits[:min(len(hits), 8)] {
		result.Results = append(result.Results, h.ref)
	}
	return result, nil
}
