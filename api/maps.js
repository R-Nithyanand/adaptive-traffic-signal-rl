const axios = require('axios');

function getMapsApiKey() {
    const apiKey = process.env.GMAPS_API_KEY || process.env.GOOGLE_MAPS_API_KEY;
    if (!apiKey) {
        throw new Error('Google Maps API key is missing. Set GMAPS_API_KEY or GOOGLE_MAPS_API_KEY.');
    }
    return apiKey;
}

const getAddressCoordinate = async (address) => {
    const apiKey = getMapsApiKey();
    const url = `https://maps.googleapis.com/maps/api/geocode/json?address=${encodeURIComponent(address)}&key=${apiKey}`;

    const response = await axios.get(url);
    if (response.data.status === 'OK') {
        const location = response.data.results[0].geometry.location;
        return {
            ltd: location.lat,
            lng: location.lng
        };
    } else {
        throw new Error(`Geocoding failed: ${response.data.status}`);
    }
};

const getDistanceAndTime = async (origin, destination) => {
    const apiKey = getMapsApiKey();
    const url = `https://maps.googleapis.com/maps/api/distancematrix/json?origins=${encodeURIComponent(origin)}&destinations=${encodeURIComponent(destination)}&key=${apiKey}`;

    const response = await axios.get(url);
    if (response.data.status === 'OK') {
        console.log("response");
        console.log(response);
        const element = response.data.rows[0].elements[0];
        if (element.status === 'OK') {
            return {
                distance: element.distance,
                duration: element.duration
            };
        } else {
            throw new Error(`Distance Matrix API error: ${element.status}`);
        }
    } else {
        throw new Error(`Distance Matrix API error: ${response.data.status}`);
    }
};



module.exports = { getAddressCoordinate, getDistanceAndTime };