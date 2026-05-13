const express = require('express');
const cors = require('cors');
const { getAddressCoordinate, getDistanceAndTime } = require('./maps');

const app = express();
const port = 5000;

app.use(cors());
app.use(express.json());

// Get coordinates from address
app.get('/api/geocode', async (req, res) => {
    try {
        const { address } = req.query;
        if (!address) {
            return res.status(400).json({ error: 'Address is required' });
        }
        const coordinates = await getAddressCoordinate(address);
        res.json(coordinates);
    } catch (error) {
        res.status(500).json({ error: error.message });
    }
});

// Get distance and time between two locations
app.get('/api/distance', async (req, res) => {
    try {
        const { origin, destination } = req.query;
        if (!origin || !destination) {
            return res.status(400).json({ error: 'Origin and destination are required' });
        }
        const result = await getDistanceAndTime(origin, destination);
        res.json(result);
    } catch (error) {
        res.status(500).json({ error: error.message });
    }
});


app.listen(port, () => {
    console.log(`Maps API server running on http://localhost:${port}`);
});